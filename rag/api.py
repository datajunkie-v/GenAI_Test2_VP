"""FastAPI service in front of the workflow.

POST /query     ask a question
GET  /documents list what is indexed

Run:  uvicorn rag.api:app --port 8000
"""

from contextlib import asynccontextmanager
from pathlib import Path
import asyncio
import json
import logging
import threading
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError, field_validator

from rag.config import ROOT, load_config
from rag.graph import Workflow
from rag.models import ModelUnavailable, make_embedder, make_llm
from rag.store import Index

log = logging.getLogger("rag.api")
TRACE_FILE = ROOT / "logs" / "trace.jsonl"


class QueryIn(BaseModel):
    question: str

    @field_validator("question")
    @classmethod
    def not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("question must not be empty")
        return v


class Service:
    """Holds everything loaded at startup plus the readiness state."""

    def __init__(self, cfg: dict, llm=None, embedder=None):
        self.cfg = cfg
        self.workflow = None
        self.index = None
        self.problem = "starting"
        try:
            self.index = Index(cfg["corpus"]["index_dir"])
        except FileNotFoundError as e:
            self.problem = str(e)
            return
        self.llm = llm or make_llm(cfg)
        self.embedder = embedder or make_embedder(cfg)
        self.workflow = Workflow(cfg, self.index, self.llm, self.embedder)
        self.problem = None

    def check_models(self) -> None:
        """Confirms the local models are pulled and loads the LLM into memory."""
        if self.workflow is None:
            return
        try:
            for model in (self.llm, self.embedder):
                if hasattr(model, "check"):
                    model.check()
            if self.cfg["api"].get("warmup"):
                self.llm.complete("Say OK.", max_tokens=2)
            self.problem = None
        except ModelUnavailable as e:
            self.problem = str(e)
            log.error("model not available: %s", e)


def error(status: int, message: str, request_id: str | None = None) -> JSONResponse:
    body = {"detail": message}
    if request_id:
        body["request_id"] = request_id
    return JSONResponse(status_code=status, content=body)


def create_app(cfg: dict | None = None, llm=None, embedder=None, check_models: bool = True) -> FastAPI:
    cfg = cfg or load_config()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.service = Service(cfg, llm, embedder)
        if check_models:
            # run in the background so the service is up (and /documents works) immediately
            threading.Thread(target=app.state.service.check_models, daemon=True).start()
        yield

    app = FastAPI(title="Python docs RAG assistant", lifespan=lifespan)

    @app.get("/documents")
    def documents(request: Request):
        service: Service = request.app.state.service
        if service.index is None:
            return error(503, service.problem)
        return {"documents": service.index.documents}

    @app.post("/query")
    async def query(request: Request):
        service: Service = request.app.state.service
        request_id = uuid.uuid4().hex
        max_chars = cfg["api"]["max_question_chars"]

        if "application/json" not in request.headers.get("content-type", ""):
            return error(415, "send the question as JSON: {\"question\": \"...\"}", request_id)
        raw = await request.body()
        if len(raw) > max_chars * 4 + 1024:
            return error(413, f"request body too large (question limit is {max_chars} characters)", request_id)
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return error(400, "body is not valid JSON", request_id)
        if not isinstance(payload, dict):
            return error(422, "body must be a JSON object with a 'question' field", request_id)
        try:
            question = QueryIn(**payload).question
        except ValidationError as e:
            return error(422, "; ".join(err["msg"] for err in e.errors()), request_id)
        if len(question) > max_chars:
            return error(413, f"question is longer than {max_chars} characters", request_id)

        if service.workflow is None or (service.problem and service.problem != "starting"):
            return error(503, f"service not ready: {service.problem}", request_id)

        try:
            result = await asyncio.wait_for(asyncio.to_thread(service.workflow.run, question),
                                            timeout=cfg["api"]["request_timeout_s"])
        except asyncio.TimeoutError:
            return JSONResponse(status_code=504, content={
                "request_id": request_id, "answer": "The request timed out before an answer was ready.",
                "refused": True, "citations": [], "retrieved": [], "retained": [], "verified": None,
                "retries": 0, "termination": "timeout",
                "latency_s": float(cfg["api"]["request_timeout_s"])})
        except ModelUnavailable as e:
            service.problem = str(e)
            return error(503, f"local model not available: {e}", request_id)
        except Exception:
            log.exception("query %s failed", request_id)
            return error(500, "internal error while answering; see server log", request_id)

        trace = result.pop("trace", [])
        _write_trace(request_id, question, result, trace)
        return {"request_id": request_id, **result}

    return app


def _write_trace(request_id: str, question: str, result: dict, trace: list[dict]) -> None:
    """Per-request node trace with timings, for debugging (one JSON line each)."""
    try:
        TRACE_FILE.parent.mkdir(exist_ok=True)
        with open(TRACE_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps({"request_id": request_id, "question": question,
                                "termination": result["termination"],
                                "latency_s": result["latency_s"], "nodes": trace}) + "\n")
    except OSError:
        log.warning("could not write trace file %s", TRACE_FILE)


app = create_app()

"""Loads config.yaml. Paths in the config are resolved relative to the repo root."""

from pathlib import Path
from typing import Any
import os

import yaml

ROOT = Path(__file__).resolve().parent.parent


def load_config(path: str | os.PathLike | None = None) -> dict[str, Any]:
    path = Path(path or os.environ.get("RAG_CONFIG", ROOT / "config.yaml"))
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg["corpus"]["docs_dir"] = str(ROOT / cfg["corpus"]["docs_dir"])
    cfg["corpus"]["index_dir"] = str(ROOT / cfg["corpus"]["index_dir"])
    return cfg

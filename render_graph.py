"""Writes the compiled graph as Mermaid to graph.mmd (no models or index needed)."""

from unittest.mock import MagicMock

from rag.config import ROOT, load_config
from rag.graph import Workflow

if __name__ == "__main__":
    # the graph's shape does not depend on the index or models, so stand-ins are fine here
    workflow = Workflow(load_config(), MagicMock(), MagicMock(), MagicMock())
    mermaid = workflow.graph.get_graph().draw_mermaid()
    (ROOT / "graph.mmd").write_text(mermaid, encoding="utf-8")
    print(mermaid)

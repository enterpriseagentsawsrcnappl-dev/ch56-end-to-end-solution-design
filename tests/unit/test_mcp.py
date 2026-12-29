import asyncio

from app import mcp_server
from app.agent import DesignAssistant
from app.config import Settings
from app.llm import OfflineModel
from app.seed import seed
from app.store import MemoryStore
from tests.unit.conftest import ARCHITECT


def _tool_names():
    return {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}


def _bind():
    store = MemoryStore()
    seed(store)
    settings = Settings()
    mcp_server.bind(store, DesignAssistant(store, OfflineModel(), settings), settings)


def test_mcp_server_exposes_the_five_design_tools():
    assert _tool_names() == {"design.create", "design.answer", "design.run_assistant", "risk.treat", "design.document"}


def test_mcp_create_tool_uses_the_bound_store():
    _bind()
    result = asyncio.run(mcp_server.mcp.call_tool("design.create", {"principal_id": ARCHITECT, "title": "MCP design"}))
    assert "MCP design" in str(result)


def test_mcp_document_tool_reports_a_missing_design():
    _bind()
    try:
        asyncio.run(mcp_server.mcp.call_tool("design.document", {"principal_id": ARCHITECT, "design_id": "missing"}))
        raise AssertionError("expected a refusal")
    except Exception as exc:
        assert "not found" in str(exc)

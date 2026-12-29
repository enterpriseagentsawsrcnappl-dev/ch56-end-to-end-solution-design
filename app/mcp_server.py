"""MCP server exposing the design-kit tools (Model Context Protocol, official Python SDK / FastMCP).

Run over stdio for an MCP client:  python -m app.mcp_server
Each tool takes `principal_id`, which the host verifies; the tool checks the role before acting.
The assistant tool drafts only. Risk treatment and document rendering are separate, role-checked calls.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from mcp.server.fastmcp import FastMCP

from app import tools
from app.agent import DesignAssistant
from app.config import Settings, get_settings
from app.llm import build_model
from app.seed import seed
from app.store import Store, build_store

mcp = FastMCP("end-to-end-solution-design")
_store: Store | None = None
_assistant: DesignAssistant | None = None
_settings: Settings | None = None


def bind(store: Store, assistant: DesignAssistant, settings: Settings) -> None:
    global _store, _assistant, _settings
    _store, _assistant, _settings = store, assistant, settings


def _s() -> Store:
    global _store
    if _store is None:
        settings = get_settings()
        store = build_store(settings.database_url)
        seed(store)
        bind(store, DesignAssistant(store, build_model(settings), settings), settings)
    assert _store is not None
    return _store


def _a() -> DesignAssistant:
    _s()
    assert _assistant is not None
    return _assistant


@mcp.tool(name="design.create")
def design_create(principal_id: str, title: str) -> dict[str, Any]:
    """Start a design. Solution architect only."""
    return tools.create_design(_s(), principal_id, title)


@mcp.tool(name="design.answer")
def design_answer(principal_id: str, design_id: str, question_id: str, value: str | int | bool | list[str]) -> dict[str, Any]:
    """Record an answer to one question (business owner or architect)."""
    return tools.answer_question(_s(), principal_id, design_id, question_id, value)


@mcp.tool(name="design.run_assistant")
def design_run_assistant(principal_id: str, design_id: str) -> dict[str, Any]:
    """Draft the architecture and assess risks. The assistant never answers questions or treats risks."""
    return asdict(_a().run(principal_id, design_id))


@mcp.tool(name="risk.treat")
def risk_treat(principal_id: str, design_id: str, risk_id: str, control: str | None = None,
               owner: str | None = None) -> dict[str, Any]:
    """Add a control or name an owner for a risk. Risk reviewer only."""
    return tools.set_risk_treatment(_s(), principal_id, design_id, risk_id, control, owner)


@mcp.tool(name="design.document")
def design_document(principal_id: str, design_id: str) -> dict[str, Any]:
    """Render the design document from the template. Blocked while any risk is unresolved."""
    return tools.render_document(_s(), principal_id, design_id)


if __name__ == "__main__":
    mcp.run()

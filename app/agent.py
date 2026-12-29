"""Design assistant: a plain function-calling loop that drafts. It does not decide.

The model proposes the next step. The loop accepts only the allow-listed drafting tools, runs them
with the verified principal, and stops at a final message. The assistant cannot answer questions,
cannot treat a risk, and cannot render the document; those need a person's call.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app import tools
from app.config import Settings
from app.llm import ChatModel
from app.store import Store


@dataclass
class AssistantResult:
    design_id: str
    status: str
    message: str
    next_questions: list[str] = field(default_factory=list)
    tools_used: list[str] = field(default_factory=list)
    trace: list[str] = field(default_factory=list)


class DesignAssistant:
    def __init__(self, store: Store, model: ChatModel, settings: Settings) -> None:
        self._store = store
        self._model = model
        self._settings = settings
        self._allowed = {
            "draft_architecture": lambda pid, did: tools.draft_architecture(store, pid, did),
            "assess_risks": lambda pid, did: tools.assess_risks(store, pid, did, settings.high_volume_threshold),
        }

    def run(self, principal_id: str | None, design_id: str) -> AssistantResult:
        tools.require_role(self._store, principal_id, {tools.ROLE_ARCHITECT})
        trace: list[str] = []
        used: list[str] = []
        for _ in range(self._settings.max_agent_steps):
            design = tools.get_design(self._store, design_id)
            state = {"missing": [q["id"] for q in tools.missing_questions(design)],
                     "drafted": bool(design["architecture"]), "risks_assessed": bool(design["risks"])}
            action = self._model.next_step(state)
            if "final" in action:
                trace.append("final")
                questions = state["missing"]
                return AssistantResult(design_id, design["status"], tools.mask_pii(action["final"]),
                                       next_questions=questions, tools_used=used, trace=trace)
            name = action.get("tool")
            if name not in self._allowed:
                trace.append(f"refused_tool:{name}")
                return AssistantResult(design_id, design["status"], f"refused tool {name}", tools_used=used, trace=trace)
            try:
                self._allowed[name](principal_id, design_id)
            except tools.ToolError as err:
                trace.append(f"tool_error:{name}:{err.code}")
                return AssistantResult(design_id, design["status"], err.message, tools_used=used, trace=trace)
            used.append(name)
            trace.append(f"tool:{name}")
        trace.append("step_limit")
        return AssistantResult(design_id, design["status"], "stopped at the step limit", tools_used=used, trace=trace)



def draft_worked_example(store: Store, assistant: DesignAssistant, architect_id: str | None) -> AssistantResult:
    """Architect step of the worked example: create the design, answer it, run the drafting assistant."""
    from app.seed import WORKED_ANSWERS

    design = tools.create_design(store, architect_id, "Returns desk assistant (worked example)")
    for question_id, value in WORKED_ANSWERS.items():
        tools.answer_question(store, architect_id, design["id"], question_id, value)
    return assistant.run(architect_id, design["id"])


def run_worked_example(store: Store, assistant: DesignAssistant, architect_id: str, reviewer_id: str) -> dict[str, Any]:
    """The whole worked example: architect drafts, risk reviewer names an owner for the open risk, architect renders."""
    from app.seed import WORKED_OWNER_FOR_OPEN_RISK

    result = draft_worked_example(store, assistant, architect_id)
    risk_id, owner = WORKED_OWNER_FOR_OPEN_RISK
    tools.set_risk_treatment(store, reviewer_id, result.design_id, risk_id, None, owner)
    document = tools.render_document(store, architect_id, result.design_id)
    return {"design_id": result.design_id, "assistant": result, "document": document["markdown"]}

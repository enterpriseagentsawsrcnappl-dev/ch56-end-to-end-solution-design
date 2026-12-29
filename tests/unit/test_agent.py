from app import tools
from app.agent import DesignAssistant
from app.config import Settings
from app.llm import OfflineModel
from app.tools import ToolError
from tests.unit.conftest import ARCHITECT, OWNER, answered_design


def test_assistant_asks_for_missing_answers_and_drafts_nothing(assistant, store):
    did = tools.create_design(store, ARCHITECT, "Empty")["id"]
    result = assistant.run(ARCHITECT, did)
    assert result.tools_used == [] and len(result.next_questions) == 8
    assert "missing" in result.message


def test_assistant_drafts_then_assesses_risks(assistant, store):
    did = answered_design(store)
    result = assistant.run(ARCHITECT, did)
    assert result.tools_used == ["draft_architecture", "assess_risks"]
    assert result.status == "risks_assessed" and result.next_questions == []


def test_assistant_cannot_answer_questions_on_a_person_s_behalf(store, settings):
    class Answerer(OfflineModel):
        def next_step(self, state):
            return {"tool": "answer_question"}

    did = answered_design(store)
    result = DesignAssistant(store, Answerer(), settings).run(ARCHITECT, did)
    assert result.tools_used == [] and "refused_tool:answer_question" in result.trace


def test_assistant_cannot_render_the_document(store, settings):
    class Renderer(OfflineModel):
        calls = 0

        def next_step(self, state):
            return {"tool": "render_document"}

    did = answered_design(store)
    result = DesignAssistant(store, Renderer(), settings).run(ARCHITECT, did)
    assert "refused_tool:render_document" in result.trace
    assert store.get("design", did)["document"] is None


def test_assistant_requires_the_architect_role(assistant, store):
    did = answered_design(store)
    try:
        assistant.run(OWNER, did)
        raise AssertionError("expected forbidden")
    except ToolError as err:
        assert err.code == "forbidden"


def test_assistant_stops_at_the_step_limit(store):
    class Loop(OfflineModel):
        def next_step(self, state):
            return {"tool": "draft_architecture"}

    did = answered_design(store)
    result = DesignAssistant(store, Loop(), Settings(max_agent_steps=3)).run(ARCHITECT, did)
    assert result.trace[-1] == "step_limit"


def test_assistant_message_is_masked(store, settings):
    class Leaky(OfflineModel):
        def next_step(self, state):
            return {"final": "Send the draft to dev@example.test", "stop": True}

    did = answered_design(store)
    result = DesignAssistant(store, Leaky(), settings).run(ARCHITECT, did)
    assert "example.test" not in result.message


def test_assistant_reports_a_tool_error_without_crashing(store, settings):
    did = answered_design(store)
    store.put("design", {**store.get("design", did), "answers": {}})
    result = DesignAssistant(store, OfflineModel(), settings).run(ARCHITECT, did)
    assert result.next_questions and result.tools_used == []

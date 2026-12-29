import pytest

from app import tools
from app.agent import draft_worked_example, run_worked_example
from app.seed import WORKED_ANSWERS
from app.tools import ToolError
from tests.unit.conftest import ARCHITECT, OWNER, REVIEWER, answered_design


def _drafted(store, answers=None):
    did = answered_design(store, answers)
    tools.draft_architecture(store, ARCHITECT, did)
    tools.assess_risks(store, ARCHITECT, did, 100000)
    return did


def test_every_question_is_answered_before_drafting(store):
    did = tools.create_design(store, ARCHITECT, "Partial")["id"]
    with pytest.raises(ToolError) as err:
        tools.draft_architecture(store, ARCHITECT, did)
    assert err.value.code == "conflict"


def test_answers_are_validated_by_kind(store):
    did = tools.create_design(store, ARCHITECT, "Typed")["id"]
    bad = [("REQ-03", "lots"), ("AGT-01", 9), ("AGT-02", "yes"), ("TOOL-01", ["teleport"]), ("REQ-01", "  ")]
    for qid, value in bad:
        with pytest.raises(ToolError) as err:
            tools.answer_question(store, ARCHITECT, did, qid, value)
        assert err.value.code == "invalid", qid


def test_a_number_is_not_accepted_as_a_boolean(store):
    did = tools.create_design(store, ARCHITECT, "Bool")["id"]
    with pytest.raises(ToolError):
        tools.answer_question(store, ARCHITECT, did, "REQ-03", True)


def test_answers_are_locked_once_drafted(store):
    did = _drafted(store)
    with pytest.raises(ToolError) as err:
        tools.answer_question(store, ARCHITECT, did, "REQ-01", "Someone else")
    assert err.value.code == "conflict"


def test_business_owner_can_answer_but_cannot_draft(store):
    did = tools.create_design(store, ARCHITECT, "Owner")["id"]
    tools.answer_question(store, OWNER, did, "REQ-01", "Returns desk staff")
    with pytest.raises(ToolError) as err:
        tools.draft_architecture(store, OWNER, did)
    assert err.value.code == "forbidden"


def test_architecture_has_an_approval_gate_when_an_agent_can_write(store):
    did = _drafted(store)
    names = {c["name"] for c in tools.get_design(store, did)["architecture"]}
    assert "Approval gate" in names


def test_region_pin_only_when_personal_or_financial_data(store):
    did = _drafted(store, {"DATA-01": ["public"], "TOOL-01": ["knowledge_search"], "AGT-02": False})
    names = {c["name"] for c in tools.get_design(store, did)["architecture"]}
    assert "Region pin" not in names and "Approval gate" not in names


def test_risks_are_triggered_by_the_answers(store):
    did = _drafted(store)
    ids = [r["id"] for r in tools.get_design(store, did)["risks"]]
    assert ids == ["RISK-01", "RISK-02", "RISK-03", "RISK-04", "RISK-06"]   # volume 50000 is below the threshold


def test_high_volume_triggers_the_cost_risk(store):
    did = _drafted(store, {"REQ-03": 250000})
    assert "RISK-05" in [r["id"] for r in tools.get_design(store, did)["risks"]]


def test_every_risk_has_a_control_or_an_explicit_open_item(store):
    # PRD acceptance: every risk has a control or an explicit open item.
    did = _drafted(store)
    for risk in tools.get_design(store, did)["risks"]:
        assert risk["control"] or (risk["status"] == "open" and risk["owner"] is None and risk["id"] == "RISK-06")
        assert risk["status"] in ("controlled", "open")


def test_open_risk_without_owner_blocks_the_document(store):
    did = _drafted(store)
    with pytest.raises(ToolError) as err:
        tools.render_document(store, ARCHITECT, did)
    assert err.value.code == "conflict" and "RISK-06" in err.value.message


def test_only_the_risk_reviewer_can_treat_a_risk(store):
    did = _drafted(store)
    with pytest.raises(ToolError) as err:
        tools.set_risk_treatment(store, ARCHITECT, did, "RISK-06", None, "Architecture board")
    assert err.value.code == "forbidden"


def test_treatment_needs_a_control_or_an_owner(store):
    did = _drafted(store)
    with pytest.raises(ToolError) as err:
        tools.set_risk_treatment(store, REVIEWER, did, "RISK-06", None, None)
    assert err.value.code == "invalid"


def test_document_uses_the_template_without_manual_rework(store):
    # PRD acceptance: the design document uses the template without manual rework.
    result = run_worked_example(store, _assistant(store), ARCHITECT, REVIEWER)
    md = result["document"]
    assert "{{" not in md and "}}" not in md
    for heading in ("## 1. Requirements", "## 2. Agents and tools", "## 3. Reference architecture (draft)",
                    "## 4. Risks and controls", "## 5. Open items"):
        assert heading in md


def test_worked_example_runs_through_the_kit_end_to_end(store):
    # PRD acceptance: the worked example runs through the kit end to end.
    result = run_worked_example(store, _assistant(store), ARCHITECT, REVIEWER)
    design = tools.get_design(store, result["design_id"])
    assert design["status"] == "documented"
    assert design["answers"]["REQ-03"] == WORKED_ANSWERS["REQ-03"]
    assert result["assistant"].tools_used == ["draft_architecture", "assess_risks"]
    assert "RISK-06 open, owner Architecture board" in result["document"]


def test_draft_worked_example_stops_before_risk_treatment(store):
    result = draft_worked_example(store, _assistant(store), ARCHITECT)
    design = tools.get_design(store, result.design_id)
    assert design["status"] == "risks_assessed" and design["document"] is None


def test_title_with_an_email_is_masked(store):
    design = tools.create_design(store, ARCHITECT, "Pilot for dev@example.test")
    assert "example.test" not in design["title"]


def test_unknown_principal_is_denied(store):
    with pytest.raises(ToolError) as err:
        tools.create_design(store, "NOBODY", "x")
    assert err.value.code == "forbidden"


def test_template_placeholder_without_a_value_is_refused(store):
    store.put("template", {"id": "design-doc-v1", "title": "bad", "body": "# {{title}} {{unknown}}"})
    did = _drafted(store)
    tools.set_risk_treatment(store, REVIEWER, did, "RISK-06", None, "Architecture board")
    with pytest.raises(ToolError) as err:
        tools.render_document(store, ARCHITECT, did)
    assert err.value.code == "invalid" and "unknown" in err.value.message


def _assistant(store):
    from app.agent import DesignAssistant
    from app.config import Settings
    from app.llm import OfflineModel
    return DesignAssistant(store, OfflineModel(), Settings(max_agent_steps=5))

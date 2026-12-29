import pytest
from fastapi.testclient import TestClient

from app import main
from app.agent import DesignAssistant
from app.config import Settings
from app.llm import OfflineModel
from app.seed import seed
from app.store import MemoryStore
from tests.unit.conftest import ARCHITECT, OWNER, REVIEWER

SA = {"X-Principal-Id": ARCHITECT}
BO = {"X-Principal-Id": OWNER}
RR = {"X-Principal-Id": REVIEWER}


@pytest.fixture
def client():
    store = MemoryStore()
    seed(store)
    settings = Settings(model_provider="offline")
    main._state["store"] = store
    main._state["assistant"] = DesignAssistant(store, OfflineModel(), settings)
    return TestClient(main.app)


def _answer_all(client, did):
    from app.seed import WORKED_ANSWERS
    for qid, value in WORKED_ANSWERS.items():
        r = client.put(f"/v1/designs/{did}/answers/{qid}", json={"value": value}, headers=BO)
        assert r.status_code == 200, r.text


def test_health_and_questions(client):
    assert client.get("/health/live").json() == {"status": "ok"}
    assert len(client.get("/v1/questions", headers=SA).json()) == 8


def test_missing_header_and_unknown_principal(client):
    r = client.get("/v1/questions")
    assert r.status_code == 401 and r.json()["code"] == "unauthenticated"
    assert client.get("/v1/questions", headers={"X-Principal-Id": "NOBODY"}).status_code == 403


def test_create_design_is_architect_only(client):
    assert client.post("/v1/designs", json={"title": "x"}, headers=BO).status_code == 403
    r = client.post("/v1/designs", json={"title": "Returns"}, headers=SA)
    assert r.status_code == 201 and r.json()["status"] == "answering"


def test_answer_validation_uses_the_error_envelope(client):
    did = client.post("/v1/designs", json={"title": "x"}, headers=SA).json()["id"]
    r = client.put(f"/v1/designs/{did}/answers/REQ-03", json={"value": "many"}, headers=BO)
    assert r.status_code == 422 and r.json()["code"] == "invalid"
    assert client.put(f"/v1/designs/{did}/answers/NOPE-99", json={"value": "x"}, headers=BO).status_code == 404


def test_assistant_run_reports_drafts(client):
    did = client.post("/v1/designs", json={"title": "x"}, headers=SA).json()["id"]
    _answer_all(client, did)
    r = client.post(f"/v1/designs/{did}/assistant/run", headers=SA)
    assert r.status_code == 200 and r.json()["tools_used"] == ["draft_architecture", "assess_risks"]


def test_document_is_blocked_until_the_risk_has_an_owner(client):
    did = client.post("/v1/designs", json={"title": "x"}, headers=SA).json()["id"]
    _answer_all(client, did)
    client.post(f"/v1/designs/{did}/assistant/run", headers=SA)
    assert client.post(f"/v1/designs/{did}/document", headers=SA).status_code == 409
    treat = client.post(f"/v1/designs/{did}/risks/RISK-06/treatment", json={"owner": "Architecture board"}, headers=RR)
    assert treat.status_code == 200 and treat.json()["owner"] == "Architecture board"
    doc = client.post(f"/v1/designs/{did}/document", headers=SA)
    assert doc.status_code == 200 and "## 5. Open items" in doc.json()["markdown"]


def test_architect_cannot_treat_risks(client):
    did = client.post("/v1/designs", json={"title": "x"}, headers=SA).json()["id"]
    _answer_all(client, did)
    client.post(f"/v1/designs/{did}/assistant/run", headers=SA)
    r = client.post(f"/v1/designs/{did}/risks/RISK-06/treatment", json={"owner": "me"}, headers=SA)
    assert r.status_code == 403


def test_worked_example_endpoint_drafts_the_example(client):
    r = client.post("/v1/worked-example", headers=SA)
    assert r.status_code == 201 and r.json()["tools_used"] == ["draft_architecture", "assess_risks"]
    design_id = r.json()["design_id"]
    assert client.get(f"/v1/designs/{design_id}", headers=SA).json()["status"] == "risks_assessed"


def test_templates_and_designs_list(client):
    assert client.get("/v1/templates", headers=SA).json()[0]["id"] == "design-doc-v1"
    assert client.get("/v1/designs", headers=RR).status_code == 200


def test_openapi_documents_every_route(client):
    spec = client.get("/openapi.json").json()
    for path in ("/v1/me", "/v1/questions", "/v1/templates", "/v1/designs", "/v1/designs/{design_id}",
                 "/v1/designs/{design_id}/answers/{question_id}", "/v1/designs/{design_id}/assistant/run",
                 "/v1/designs/{design_id}/risks/{risk_id}/treatment", "/v1/designs/{design_id}/document",
                 "/v1/worked-example"):
        operation = next(iter(spec["paths"][path].values()))
        assert operation["summary"] and operation["tags"], path
    assert client.get("/docs").status_code == 200

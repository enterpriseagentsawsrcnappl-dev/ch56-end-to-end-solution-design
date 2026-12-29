"""Tools for the design kit. Plain Python; the assistant, the REST API and the MCP server all call these.

The kit writes drafts. It never answers questions for a person, never approves a risk, and never
marks a design as decided. Roles come from the verified principal (X-Principal-Id), not the body.
"""

from __future__ import annotations

import re
from typing import Any

from app.store import Store

ROLE_ARCHITECT = "solution_architect"
ROLE_OWNER = "business_owner"
ROLE_RISK = "risk_reviewer"
ALL_ROLES = {ROLE_ARCHITECT, ROLE_OWNER, ROLE_RISK}
PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
WRITE_TOOLS = {"create_ticket", "send_email", "payment_refund"}

QUESTIONS: list[dict[str, Any]] = [
    {"id": "REQ-01", "category": "requirements", "kind": "text", "text": "Who are the users of the agent?"},
    {"id": "REQ-02", "category": "requirements", "kind": "text", "text": "Which business outcome is measured?"},
    {"id": "REQ-03", "category": "requirements", "kind": "int", "text": "Expected requests per month?"},
    {"id": "AGT-01", "category": "agents", "kind": "int", "text": "How many agents are needed (1 to 5)?"},
    {"id": "AGT-02", "category": "agents", "kind": "bool", "text": "Can an agent act without a person in the loop?"},
    {"id": "TOOL-01", "category": "tools", "kind": "multi", "text": "Which tools must the agents call?",
     "options": ["knowledge_search", "crm_lookup", "create_ticket", "send_email", "payment_refund"]},
    {"id": "DATA-01", "category": "data", "kind": "multi", "text": "Which data classes does the solution handle?",
     "options": ["public", "internal", "personal", "financial"]},
    {"id": "DATA-02", "category": "data", "kind": "text", "text": "Which AWS region must the data stay in?"},
]
QUESTION_IDS = {q["id"]: q for q in QUESTIONS}

TOOL_SERVICES = {
    "knowledge_search": "Amazon Bedrock Knowledge Bases",
    "crm_lookup": "AWS Lambda (read tool behind AgentCore Gateway)",
    "create_ticket": "AWS Lambda (ticket tool behind AgentCore Gateway)",
    "send_email": "Amazon SES via AWS Lambda (write tool)",
    "payment_refund": "AWS Lambda (payments adapter, sandbox only)",
}

RISKS: list[dict[str, Any]] = [
    {"id": "RISK-01", "text": "An agent performs a write action without a person approving it",
     "control": "Approval gate (AWS Step Functions task token) before every write"},
    {"id": "RISK-02", "text": "Personal or financial data is processed outside the agreed region",
     "control": "Region pin with an AWS Organizations service control policy"},
    {"id": "RISK-03", "text": "Instructions inside retrieved content steer the agent",
     "control": "Retrieved text is data only; tool allow-list; output checks"},
    {"id": "RISK-04", "text": "A tool gets more access than it needs",
     "control": "Least-privilege IAM role per tool"},
    {"id": "RISK-05", "text": "Model cost grows faster than value at high volume",
     "control": None},
    {"id": "RISK-06", "text": "Lock-in to one model provider",
     "control": None},
]

TEMPLATE_ID = "design-doc-v1"
TEMPLATE = """# Design: {{title}}

Owner: {{owner}}

## 1. Requirements
{{requirements}}

## 2. Agents and tools
{{agents_and_tools}}

## 3. Reference architecture (draft)
{{architecture}}

## 4. Risks and controls
{{risks}}

## 5. Open items
{{open_items}}
"""


class ToolError(Exception):
    """A refused or failed action. `code` maps to an HTTP status in the API."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def mask_pii(text: str) -> str:
    return EMAIL_RE.sub("[email masked]", text)


def require_role(store: Store, principal_id: str | None, roles: set[str]) -> dict[str, Any]:
    """Deny by default: unknown principals and principals without one of `roles` are refused."""
    if not principal_id:
        raise ToolError("unauthenticated", "principal header is required")
    staff = store.get("staff", principal_id)
    if staff is None or staff["role"] not in roles:
        raise ToolError("forbidden", "principal is not allowed to perform this action")
    return staff


def get_design(store: Store, design_id: str) -> dict[str, Any]:
    design = store.get("design", design_id)
    if design is None:
        raise ToolError("not_found", "design not found")
    return design


def create_design(store: Store, principal_id: str | None, title: str) -> dict[str, Any]:
    require_role(store, principal_id, {ROLE_ARCHITECT})
    if not title.strip():
        raise ToolError("invalid", "title is required")
    return store.put("design", {"title": mask_pii(title.strip())[:120], "owner": principal_id, "status": "answering",
                                "answers": {}, "architecture": [], "risks": [], "document": None})


def list_designs(store: Store, principal_id: str | None) -> list[dict[str, Any]]:
    require_role(store, principal_id, ALL_ROLES)
    return sorted(store.list("design"), key=lambda d: d["id"])


def check_answer(question: dict[str, Any], value: Any) -> Any:
    kind = question["kind"]
    if kind == "text":
        if not isinstance(value, str) or not value.strip() or len(value) > 300:
            raise ToolError("invalid", f"{question['id']} needs text of 1 to 300 characters")
        return mask_pii(value.strip())
    if kind == "int":
        if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > 10_000_000:
            raise ToolError("invalid", f"{question['id']} needs a whole number")
        if question["id"] == "AGT-01" and not 1 <= value <= 5:
            raise ToolError("invalid", "AGT-01 must be between 1 and 5")
        return value
    if kind == "bool":
        if not isinstance(value, bool):
            raise ToolError("invalid", f"{question['id']} needs true or false")
        return value
    if kind == "multi":
        if not isinstance(value, list) or not all(v in question["options"] for v in value):
            raise ToolError("invalid", f"{question['id']} needs a list from: {', '.join(question['options'])}")
        return sorted(set(value))
    raise ToolError("invalid", "unknown question kind")


def answer_question(store: Store, principal_id: str | None, design_id: str, question_id: str, value: Any) -> dict[str, Any]:
    require_role(store, principal_id, {ROLE_OWNER, ROLE_ARCHITECT})
    design = get_design(store, design_id)
    if question_id not in QUESTION_IDS:
        raise ToolError("not_found", "question not found")
    if design["status"] != "answering":
        raise ToolError("conflict", "answers are locked once the design is drafted")
    design["answers"][question_id] = check_answer(QUESTION_IDS[question_id], value)
    return store.put("design", design)


def missing_questions(design: dict[str, Any]) -> list[dict[str, Any]]:
    return [q for q in QUESTIONS if q["id"] not in design["answers"]]


def draft_architecture(store: Store, principal_id: str | None, design_id: str) -> dict[str, Any]:
    require_role(store, principal_id, {ROLE_ARCHITECT})
    design = get_design(store, design_id)
    if missing_questions(design):
        raise ToolError("conflict", "answer every question before drafting")
    answers = design["answers"]
    components = _components(answers)
    design.update(architecture=components, risks=[], status="drafted")
    return store.put("design", design)


def _components(answers: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = [
        {"name": "Entry point", "service": "Amazon API Gateway", "why": ["REQ-01"]},
        {"name": "Sign-in", "service": "Amazon Cognito", "why": ["REQ-01"]},
        {"name": "Observability", "service": "Amazon CloudWatch", "why": ["REQ-03"]},
    ]
    tools = answers["TOOL-01"]
    data = answers["DATA-01"]
    if answers["AGT-01"] > 0:
        items.append({"name": "Agent runtime", "service": "Amazon Bedrock AgentCore Runtime", "why": ["AGT-01"]})
        items.append({"name": "Model access", "service": "Amazon Bedrock", "why": ["AGT-01"]})
    for tool in tools:
        items.append({"name": f"Tool: {tool}", "service": TOOL_SERVICES[tool], "why": ["TOOL-01"]})
    if WRITE_TOOLS & set(tools) or answers["AGT-02"]:
        items.append({"name": "Approval gate", "service": "AWS Step Functions (task token)", "why": ["AGT-02", "TOOL-01"]})
    if {"internal", "personal", "financial"} & set(data):
        items.append({"name": "Case state", "service": "Amazon DynamoDB", "why": ["DATA-01"]})
    if {"personal", "financial"} & set(data):
        items.append({"name": "Encryption", "service": "AWS KMS (customer managed key)", "why": ["DATA-01"]})
        items.append({"name": "Secrets", "service": "AWS Secrets Manager", "why": ["DATA-01"]})
        items.append({"name": "Region pin", "service": "AWS Organizations service control policy", "why": ["DATA-02"]})
    return items


def assess_risks(store: Store, principal_id: str | None, design_id: str, volume_threshold: int) -> list[dict[str, Any]]:
    """Every risk that the answers trigger. A risk without a control stays open until a reviewer owns it."""
    require_role(store, principal_id, {ROLE_ARCHITECT})
    design = get_design(store, design_id)
    if design["status"] == "answering":
        raise ToolError("conflict", "draft the architecture before assessing risks")
    answers = design["answers"]
    tools = set(answers["TOOL-01"])
    data = set(answers["DATA-01"])
    triggered = {
        "RISK-01": bool(WRITE_TOOLS & tools) or answers["AGT-02"],
        "RISK-02": bool({"personal", "financial"} & data),
        "RISK-03": "knowledge_search" in tools,
        "RISK-04": bool(tools),
        "RISK-05": answers["REQ-03"] >= volume_threshold,
        "RISK-06": True,
    }
    risks = []
    for risk in RISKS:
        if not triggered[risk["id"]]:
            continue
        status = "controlled" if risk["control"] else "open"
        risks.append({"id": risk["id"], "text": risk["text"], "control": risk["control"], "status": status,
                      "owner": None})
    design.update(risks=risks, status="risks_assessed")
    store.put("design", design)
    return risks


def set_risk_treatment(store: Store, principal_id: str | None, design_id: str, risk_id: str,
                       control: str | None, owner: str | None) -> dict[str, Any]:
    """Risk reviewer: add a control, or name an owner for an open risk. Nothing is approved silently."""
    require_role(store, principal_id, {ROLE_RISK})
    design = get_design(store, design_id)
    risk = next((r for r in design["risks"] if r["id"] == risk_id), None)
    if risk is None:
        raise ToolError("not_found", "risk not found on this design")
    if control and control.strip():
        risk["control"] = control.strip()
        risk["status"] = "controlled"
    if owner and owner.strip():
        risk["owner"] = owner.strip()
    if not control and not owner:
        raise ToolError("invalid", "give a control or an owner")
    design["status"] = "risks_assessed"
    store.put("design", design)
    return risk


def unresolved_risks(design: dict[str, Any]) -> list[str]:
    """Risks with neither a control nor a named owner. Each must be resolved before a document is produced."""
    return [r["id"] for r in design["risks"] if r["status"] != "controlled" and not r.get("owner")]


def render_document(store: Store, principal_id: str | None, design_id: str) -> dict[str, Any]:
    require_role(store, principal_id, {ROLE_ARCHITECT})
    design = get_design(store, design_id)
    if not design["architecture"] or not design["risks"]:
        raise ToolError("conflict", "draft the architecture and assess risks first")
    blocked = unresolved_risks(design)
    if blocked:
        raise ToolError("conflict", f"risks without a control or owner: {', '.join(blocked)}")
    template = store.get("template", TEMPLATE_ID)
    if template is None:
        raise ToolError("not_found", "template not found")
    values = _values(design)
    body = template["body"]

    def fill(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in values:
            raise ToolError("invalid", f"template placeholder {key} has no value")
        return values[key]

    markdown = PLACEHOLDER_RE.sub(fill, body)
    design.update(document=markdown, status="documented")
    store.put("design", design)
    return {"design_id": design_id, "markdown": markdown}


def _values(design: dict[str, Any]) -> dict[str, str]:
    answers = design["answers"]
    requirements = "\n".join(f"- {qid}: {answers[qid]}" for qid in ("REQ-01", "REQ-02", "REQ-03", "DATA-02"))
    agents_and_tools = (
        f"- Agents: {answers['AGT-01']}\n- Act without a person: {'yes' if answers['AGT-02'] else 'no'}\n"
        f"- Tools: {', '.join(answers['TOOL-01']) or 'none'}\n- Data classes: {', '.join(answers['DATA-01'])}"
    )
    architecture = "\n".join(f"- {c['name']}: {c['service']} (from {', '.join(c['why'])})" for c in design["architecture"])
    risks = "\n".join(f"- {r['id']} {r['text']}: {r['control'] or 'no control yet'} [{r['status']}]" for r in design["risks"])
    open_items = "\n".join(f"- {r['id']} open, owner {r['owner']}" for r in design["risks"] if r["status"] != "controlled") or "- none"
    return {"title": design["title"], "owner": design["owner"], "requirements": requirements,
            "agents_and_tools": agents_and_tools, "architecture": architecture, "risks": risks,
            "open_items": open_items}


def list_templates(store: Store, principal_id: str | None) -> list[dict[str, Any]]:
    require_role(store, principal_id, ALL_ROLES)
    return [{"id": t["id"], "title": t["title"]} for t in store.list("template")]

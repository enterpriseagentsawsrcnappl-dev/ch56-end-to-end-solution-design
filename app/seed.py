"""Demo data: staff, the design-document template and a synthetic worked example. No customer data."""

from __future__ import annotations

from app.store import Store
from app.tools import TEMPLATE, TEMPLATE_ID

STAFF = [
    {"id": "SA-001", "name": "Synthetic Architect", "role": "solution_architect"},
    {"id": "BO-001", "name": "Synthetic Business Owner", "role": "business_owner"},
    {"id": "RR-001", "name": "Synthetic Risk Reviewer", "role": "risk_reviewer"},
]

# Worked example: a returns desk assistant for a fictional retailer. Every answer is synthetic.
WORKED_ANSWERS = {
    "REQ-01": "Returns desk staff at a fictional retailer",
    "REQ-02": "Median time to decide a return falls from 2 days to under 4 hours",
    "REQ-03": 50000,
    "AGT-01": 2,
    "AGT-02": True,
    "TOOL-01": ["knowledge_search", "create_ticket", "payment_refund"],
    "DATA-01": ["internal", "personal", "financial"],
    "DATA-02": "eu-west-2",
}
WORKED_OWNER_FOR_OPEN_RISK = ("RISK-06", "Architecture board")


def seed(store: Store) -> None:
    if store.list("staff"):
        return
    for person in STAFF:
        store.put("staff", person)
    store.put("template", {"id": TEMPLATE_ID, "title": "Solution design document (v1)", "body": TEMPLATE})

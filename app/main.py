"""HTTP API for the end-to-end solution design kit. Swagger UI at /docs, OpenAPI at /openapi.json.

The caller identifies itself with X-Principal-Id (set by the gateway). The kit drafts; people decide.
Errors use the envelope {"code", "message"}.
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import mcp_server
from app import tools
from app.agent import DesignAssistant, draft_worked_example
from app.config import Settings, get_settings
from app.llm import build_model
from app.seed import seed
from app.store import Store, build_store
from app.tools import ToolError

app = FastAPI(
    title="End-to-End Agentic Solution Design Kit (ch56)",
    version="0.1.0",
    description="Structured questions, a draft reference architecture, risks with controls or named owners, "
                "and a design document from a template, plus a worked example. The kit drafts; people decide. "
                "Synthetic data only. PRD: PRD-CH56-END-TO-END-SOLUTION-DESIGN.",
)

STATUS_FOR_CODE = {"unauthenticated": 401, "forbidden": 403, "not_found": 404, "conflict": 409, "invalid": 422}


class ErrorOut(BaseModel):
    code: str
    message: str


class StaffOut(BaseModel):
    id: str
    name: str
    role: str


class QuestionOut(BaseModel):
    id: str
    category: str
    kind: str
    text: str
    options: list[str] | None = None


class DesignIn(BaseModel):
    title: str = Field(min_length=1, max_length=120, examples=["Returns desk assistant"])


class AnswerIn(BaseModel):
    value: str | int | bool | list[str] = Field(
        description="Answer in the question's kind: text, int, bool or a list of options.")


class RiskTreatmentIn(BaseModel):
    control: str | None = Field(default=None, max_length=300, description="A control that treats the risk.")
    owner: str | None = Field(default=None, max_length=120, description="Named owner for an open risk.")


class RiskOut(BaseModel):
    id: str
    text: str
    control: str | None = None
    status: str
    owner: str | None = None


class ComponentOut(BaseModel):
    name: str
    service: str
    why: list[str]


class DesignOut(BaseModel):
    id: str
    title: str
    owner: str
    status: str
    answers: dict[str, Any]
    architecture: list[ComponentOut]
    risks: list[RiskOut]
    document: str | None = None


class AssistantOut(BaseModel):
    design_id: str
    status: str
    message: str
    next_questions: list[str]
    tools_used: list[str]
    trace: list[str]


class DocumentOut(BaseModel):
    design_id: str
    markdown: str


class TemplateOut(BaseModel):
    id: str
    title: str


_state: dict[str, Any] = {}


def get_store() -> Store:
    return _state["store"]


def get_assistant() -> DesignAssistant:
    return _state["assistant"]


def get_principal(request: Request) -> str:
    principal = request.headers.get("X-Principal-Id")
    if not principal:
        raise ToolError("unauthenticated", "X-Principal-Id header is required")
    return principal


@app.on_event("startup")
def startup() -> None:
    settings: Settings = get_settings()
    store = build_store(settings.database_url)
    seed(store)
    _state["store"] = store
    _state["assistant"] = DesignAssistant(store, build_model(settings), settings)
    mcp_server.bind(store, _state["assistant"], settings)


@app.exception_handler(ToolError)
async def tool_error(request: Request, exc: ToolError) -> JSONResponse:
    return JSONResponse(status_code=STATUS_FOR_CODE.get(exc.code, 400), content={"code": exc.code, "message": exc.message})


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0]
    where = ".".join(str(part) for part in first.get("loc", []))
    return JSONResponse(status_code=422, content={"code": "invalid", "message": f"{where}: {first.get('msg')}"})


def _design_out(design: dict[str, Any]) -> DesignOut:
    return DesignOut(**design)


@app.get("/health/live", tags=["health"], summary="Liveness probe")
def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"], summary="Readiness probe")
def ready() -> dict[str, Any]:
    settings = get_settings()
    return {"status": "ok", "model": settings.model_provider, "store": "postgres" if settings.database_url else "memory"}


@app.get("/v1/me", response_model=StaffOut, tags=["identity"], summary="Who the caller is and its role",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def me(principal: str = Depends(get_principal), store: Store = Depends(get_store)) -> StaffOut:
    return StaffOut(**tools.require_role(store, principal, tools.ALL_ROLES))


@app.get("/v1/questions", response_model=list[QuestionOut], tags=["designs"],
         summary="The question set for requirements, agents, tools and data",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def questions(principal: str = Depends(get_principal), store: Store = Depends(get_store)) -> list[QuestionOut]:
    tools.require_role(store, principal, tools.ALL_ROLES)
    return [QuestionOut(**q) for q in tools.QUESTIONS]


@app.get("/v1/templates", response_model=list[TemplateOut], tags=["documents"], summary="Design document templates",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def templates(principal: str = Depends(get_principal), store: Store = Depends(get_store)) -> list[TemplateOut]:
    return [TemplateOut(**t) for t in tools.list_templates(store, principal)]


@app.post("/v1/designs", response_model=DesignOut, status_code=201, tags=["designs"],
          summary="Start a design (solution architect)", responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def create(body: DesignIn, principal: str = Depends(get_principal), store: Store = Depends(get_store)) -> DesignOut:
    return _design_out(tools.create_design(store, principal, body.title))


@app.get("/v1/designs", response_model=list[DesignOut], tags=["designs"], summary="List designs",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def list_all(principal: str = Depends(get_principal), store: Store = Depends(get_store)) -> list[DesignOut]:
    return [_design_out(d) for d in tools.list_designs(store, principal)]


@app.get("/v1/designs/{design_id}", response_model=DesignOut, tags=["designs"], summary="Get one design",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}})
def get_one(design_id: str, principal: str = Depends(get_principal), store: Store = Depends(get_store)) -> DesignOut:
    tools.require_role(store, principal, tools.ALL_ROLES)
    return _design_out(tools.get_design(store, design_id))


@app.put("/v1/designs/{design_id}/answers/{question_id}", response_model=DesignOut, tags=["designs"],
         summary="Record an answer (business owner or architect)",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut},
                    409: {"model": ErrorOut}, 422: {"model": ErrorOut}})
def answer(design_id: str, question_id: str, body: AnswerIn, principal: str = Depends(get_principal),
           store: Store = Depends(get_store)) -> DesignOut:
    return _design_out(tools.answer_question(store, principal, design_id, question_id, body.value))


@app.post("/v1/designs/{design_id}/assistant/run", response_model=AssistantOut, tags=["assistant"],
          summary="Run the drafting assistant: draft the architecture, then assess risks",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}})
def run_assistant(design_id: str, principal: str = Depends(get_principal)) -> AssistantOut:
    return AssistantOut(**get_assistant().run(principal, design_id).__dict__)


@app.post("/v1/designs/{design_id}/risks/{risk_id}/treatment", response_model=RiskOut, tags=["risks"],
          summary="Risk reviewer adds a control or names an owner for a risk",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}, 422: {"model": ErrorOut}})
def treat_risk(design_id: str, risk_id: str, body: RiskTreatmentIn, principal: str = Depends(get_principal),
               store: Store = Depends(get_store)) -> RiskOut:
    return RiskOut(**tools.set_risk_treatment(store, principal, design_id, risk_id, body.control, body.owner))


@app.post("/v1/designs/{design_id}/document", response_model=DocumentOut, tags=["documents"],
          summary="Render the design document from the template (blocked while any risk is unresolved)",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}, 409: {"model": ErrorOut}})
def document(design_id: str, principal: str = Depends(get_principal), store: Store = Depends(get_store)) -> DocumentOut:
    return DocumentOut(**tools.render_document(store, principal, design_id))


@app.post("/v1/worked-example", response_model=AssistantOut, status_code=201, tags=["designs"],
          summary="Create the worked example and draft it (architect). Risk treatment and the document follow as separate calls",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def worked(principal: str = Depends(get_principal), store: Store = Depends(get_store)) -> AssistantOut:
    return AssistantOut(**draft_worked_example(store, get_assistant(), principal).__dict__)

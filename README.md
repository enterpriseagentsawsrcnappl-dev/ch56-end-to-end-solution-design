# ch56 End-to-End Agentic Solution Design Kit

A design kit that takes a business problem through requirements, agent design, a draft AWS reference
architecture, a risk review, and a design document rendered from a template. It includes one worked example
(a returns desk assistant for a fictional retailer). The kit writes drafts. A person answers the questions,
a risk reviewer treats the risks, and the architect renders the document.

All content is synthetic. No customer data.

## Architecture and flow diagrams

Full versions with notes are in [`docs/`](docs/): [architecture](docs/architecture.md), [request flow](docs/request-flow.md), [agentic flow](docs/agentic-flow.md), and [MCP and tool invocations](docs/mcp-agent-invocations.md).

```mermaid
flowchart LR
  GW["Gateway"] --> API["FastAPI routes"]
  API --> AGENT["DesignAssistant (drafts only)"]
  API --> TOOLS["Questions, architecture, risks, template"]
  AGENT --> TOOLS
  AGENT --> LLM["ChatModel (offline or Bedrock)"]
  TOOLS --> STORE["Store (memory or PostgreSQL)"]
```

```mermaid
sequenceDiagram
  participant C as "Client"
  participant API as "FastAPI"
  participant AG as "DesignAssistant"
  C->>API: POST /v1/designs/{design_id}/assistant/run
  API->>AG: run(principal_id, design_id)
  AG-->>API: status, next questions
  API-->>C: 200 AssistantOut
```

```mermaid
stateDiagram-v2
  [*] --> ReadState
  ReadState --> NextStep
  NextStep --> ReadState: drafting tool ran
  NextStep --> Refused: tool not allowed
  NextStep --> [*]: final message
```

```mermaid
sequenceDiagram
  participant H as "MCP host"
  participant MS as "MCP server"
  H->>MS: design.document(principal_id, design_id)
  MS-->>H: document, or blocked while a risk has no control or owner
```

## Architecture

```
design (answering) --answers (business owner or architect; validated by kind)--> all 8 answered
  -> assistant: draft_architecture -> assess_risks          (architect; drafts only)
  -> risk reviewer: treatment = control or named owner      (RR, one call per risk)
  -> render_document from the template                       (blocked while any risk has neither)
```

| File | Role |
|---|---|
| `app/tools.py` | Question set, answer validation, reference-architecture rules, risk catalogue, treatment, template rendering |
| `app/agent.py` | `DesignAssistant` (plain loop over two drafting tools), `draft_worked_example`, `run_worked_example` |
| `app/llm.py` | `OfflineModel` (workflow order) and `BedrockModel` (next step as JSON) |
| `app/store.py` | `MemoryStore` (tests) and `PostgresStore` (compose) |
| `app/seed.py` | Synthetic staff, the design-document template, the worked-example answers |
| `app/main.py` | FastAPI routes, error envelope `{code, message}`, Swagger at `/docs` |
| `app/mcp_server.py` | FastMCP server with the same tool functions |

No LangGraph: the workflow is a fixed order of drafting steps with human steps in between, and the
approval is a role-checked call rather than a graph gate, so the assistant is a plain loop.

Roles (from the store, via `X-Principal-Id`): `solution_architect` (creates designs, answers, drafts,
renders), `business_owner` (answers), `risk_reviewer` (adds a control or an owner to a risk). The assistant
can only call `draft_architecture` and `assess_risks`; it cannot answer, treat a risk, or render.

Reference architecture: built from the answers. Each component cites the question IDs it came from, for
example an approval gate (AWS Step Functions task token) when any write tool is chosen or agents may act alone.

Risks: `RISK-01` unapproved write (control: approval gate), `RISK-02` personal or financial data outside the
region (control: region pin SCP), `RISK-03` instructions in retrieved content (control: data-only handling),
`RISK-04` tool over-permission (control: least-privilege role per tool), `RISK-05` cost at high volume (no
control; open), `RISK-06` provider lock-in (no control; open). An open risk needs a named owner before a document
renders.

## Endpoints

Swagger UI: `http://localhost:19056/docs`. OpenAPI: `/openapi.json` (12 paths).

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/health/live` | none | Liveness |
| GET | `/health/ready` | none | Readiness |
| GET | `/v1/me` | any | Caller and role |
| GET | `/v1/questions` | any | The question set |
| GET | `/v1/templates` | any | Document templates |
| POST | `/v1/designs` | architect | Start a design (201) |
| GET | `/v1/designs` | any | List designs |
| GET | `/v1/designs/{design_id}` | any | One design |
| PUT | `/v1/designs/{design_id}/answers/{question_id}` | business owner or architect | Record an answer |
| POST | `/v1/designs/{design_id}/assistant/run` | architect | Draft the architecture, then assess risks |
| POST | `/v1/designs/{design_id}/risks/{risk_id}/treatment` | risk reviewer | Add a control or name an owner |
| POST | `/v1/designs/{design_id}/document` | architect | Render the document (409 while a risk is unresolved) |
| POST | `/v1/worked-example` | architect | Create and draft the worked example (201) |

Error codes: 401 `unauthenticated`, 403 `forbidden`, 404 `not_found`, 409 `conflict`, 422 `invalid`.

## MCP tools

| Tool | Arguments | Role |
|---|---|---|
| `design.create` | `principal_id`, `title` | architect |
| `design.answer` | `principal_id`, `design_id`, `question_id`, `value` | business owner or architect |
| `design.run_assistant` | `principal_id`, `design_id` | architect |
| `risk.treat` | `principal_id`, `design_id`, `risk_id`, `control?`, `owner?` | risk reviewer |
| `design.document` | `principal_id`, `design_id` | architect |

## Run with Docker Compose

```
docker compose up --build
curl -X POST -H "X-Principal-Id: SA-001" http://localhost:19056/v1/worked-example
```

Then, with the returned `design_id`: `POST /v1/designs/{id}/risks/RISK-06/treatment` as `RR-001` with
`{"owner": "Architecture board"}`, and `POST /v1/designs/{id}/document` as `SA-001`.

Ports: API `19056`, Postgres `25056` (pgvector image, local demo password only).

## Tests

```
pytest -q tests/unit --cov=app --cov-report=term
```

Measured: **40 tests passed**, total line coverage **91%** of `app/`. The PostgresStore class and the Bedrock
adapter are excluded with `# pragma: no cover`.

Acceptance criteria as tests: `test_worked_example_runs_through_the_kit_end_to_end`,
`test_every_risk_has_a_control_or_an_explicit_open_item`, `test_document_uses_the_template_without_manual_rework`
(no unfilled placeholder, all headings present). Also `test_open_risk_without_owner_blocks_the_document`.
Safety rules: the assistant cannot answer questions, treat risks or render; the architect cannot treat risks;
the business owner cannot draft; answers are locked after drafting; answers are validated by kind; a missing
template value is refused.

"Usable by a new architect in under 2 hours" is not tested (it needs a human trial).

Verified in Docker Compose (this project): `GET /health/live` returned `{"status":"ok"}` (200);
`POST /v1/worked-example` as `SA-001` created the design and ran the assistant (201, tools used
`draft_architecture`, `assess_risks`); `POST .../document` before treatment returned 409 with `RISK-06` named;
the architect's treatment attempt returned 403; the risk reviewer's owner assignment returned 200; the
document then rendered with the open item listed; `/openapi.json` listed 12 paths.

## Not exercised

- Amazon Bedrock (`BedrockModel`) is implemented for the next-step choice but needs AWS credentials; tests
  use `OfflineModel`. The design text itself is rule-based.
- AWS Well-Architected Tool, Amazon S3 (templates and outputs) and AWS Lambda are not called. Templates are
  rows in the local store and nothing is written to S3.
- Amazon DynamoDB (design records) is not used; records are in Postgres or memory.
- The reference architecture is a draft from rules, not a validated design. No vendor selection (out of scope).
- The 2-hour usability trial is not run. No production delivery is claimed.

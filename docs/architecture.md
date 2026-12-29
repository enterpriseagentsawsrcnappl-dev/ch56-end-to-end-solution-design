# Architecture: ch56 End-to-End Agentic Solution Design Kit

This diagram shows the design kit's components. The FastAPI routes and the MCP server both call the same functions in `app/tools.py`: the question set, answer validation, the reference-architecture rules, the risk catalogue and the template renderer. The `DesignAssistant` in `app/agent.py` only drafts. The chat model defaults to a workflow-order offline stand-in and calls Amazon Bedrock only when configured.

```mermaid
flowchart LR
  GW["Gateway (principal header)"] --> API["app/main.py FastAPI routes"]
  MCPH["MCP host"] --> MCP["app/mcp_server.py FastMCP tools"]
  API --> TOOLS["app/tools.py questions, architecture rules, risks, template"]
  MCP --> TOOLS
  API --> AGENT["app/agent.py DesignAssistant (drafts only)"]
  MCP --> AGENT
  AGENT --> TOOLS
  AGENT --> LLM["app/llm.py ChatModel"]
  LLM --> OFF["OfflineModel (workflow order, default)"]
  LLM --> BED["BedrockModel (Amazon Bedrock, optional)"]
  TOOLS --> STORE["app/store.py Store"]
  AGENT --> STORE
  STORE --> MEM["MemoryStore (tests)"]
  STORE --> PG["PostgresStore (compose)"]
  SEED["app/seed.py template, staff, worked-example answers"] --> STORE
```

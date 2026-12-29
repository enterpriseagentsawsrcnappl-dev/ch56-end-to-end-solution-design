# MCP and tool invocations: ch56

This sequence shows how an MCP host calls the tools in `app/mcp_server.py`. The drafting tool `design.run_assistant` runs the loop in `app/agent.py`. The human gates are checked in `app/tools.py`: `risk.treat` needs the risk reviewer role, and `design.document` is blocked while any risk has neither a control nor a named owner.

```mermaid
sequenceDiagram
  participant H as "MCP host"
  participant MS as "app/mcp_server.py"
  participant T as "app/tools.py"
  participant AG as "app/agent.py DesignAssistant"
  H->>MS: design.run_assistant(principal_id, design_id)
  MS->>AG: run(principal_id, design_id)
  AG->>T: draft_architecture, assess_risks (allow-listed)
  MS-->>H: assistant result, next questions
  H->>MS: risk.treat(principal_id, design_id, risk_id, control, owner)
  MS->>T: set_risk_treatment (risk reviewer role)
  MS-->>H: treatment recorded
  H->>MS: design.document(principal_id, design_id)
  MS->>T: render_document (architect role)
  alt any risk has no control and no owner
    T-->>MS: ToolError conflict, document blocked
    MS-->>H: refused
  else all risks treated
    T-->>MS: rendered markdown
    MS-->>H: document
  end
```

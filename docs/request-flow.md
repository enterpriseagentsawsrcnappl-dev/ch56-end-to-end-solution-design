# Request flow: ch56 run the design assistant

This sequence follows one call to `POST /v1/designs/{design_id}/assistant/run` through the architect role check, the drafting loop, the design store and the response. The assistant reads what is still missing, asks the model for the next step, and runs only the two drafting tools. A person still answers the questions and treats the risks.

```mermaid
sequenceDiagram
  participant C as "Client"
  participant API as "app/main.py"
  participant AG as "app/agent.py DesignAssistant"
  participant M as "app/llm.py ChatModel"
  participant T as "app/tools.py"
  participant S as "app/store.py Store"
  C->>API: POST /v1/designs/{design_id}/assistant/run (principal)
  API->>AG: run(principal_id, design_id)
  AG->>T: require_role(architect)
  alt unknown principal or wrong role
    API-->>C: 401 or 403 {code, message}
  else architect
    loop up to max_agent_steps
      AG->>T: get_design, missing_questions
      AG->>M: next_step(state)
      alt final
        AG-->>API: AssistantResult (next_questions)
      else draft_architecture or assess_risks
        AG->>T: run allow-listed drafting tool
        T->>S: save architecture or risks (drafts)
      end
    end
    API-->>C: 200 AssistantOut
  end
```

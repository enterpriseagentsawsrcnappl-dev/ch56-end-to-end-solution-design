# Agentic flow: ch56 DesignAssistant loop

This state diagram shows the drafting loop in `app/agent.py`. The model picks the next step from the design's state: whether questions are missing, whether an architecture is drafted, and whether risks are assessed. Only `draft_architecture` and `assess_risks` can run. Anything else is refused and stops the run. The loop never answers a question, treats a risk or renders the document.

```mermaid
stateDiagram-v2
  [*] --> ReadState
  ReadState: get_design and missing_questions
  ReadState --> NextStep
  NextStep: model.next_step(state)
  NextStep --> Final: final message
  NextStep --> Allowed: draft_architecture or assess_risks
  NextStep --> Refused: any other tool
  Allowed: run drafting tool (architect role)
  Allowed --> ReadState
  Refused --> [*]
  Final --> [*]
  NextStep --> StepLimit: max_agent_steps reached
  StepLimit --> [*]
```

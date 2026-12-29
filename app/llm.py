"""Model adapter for the design assistant. It chooses the next step; it never answers questions.

OfflineModel follows the workflow order and is deterministic (tests and the local demo).
BedrockModel asks a Bedrock model for the next step as JSON when DESIGN_MODEL_PROVIDER=bedrock.
"""

from __future__ import annotations

import json
from typing import Any, Protocol

from app.config import Settings

STEPS = ("ask_missing_questions", "draft_architecture", "assess_risks")


class ChatModel(Protocol):
    name: str

    def next_step(self, state: dict[str, Any]) -> dict[str, Any]: ...


class OfflineModel:
    name = "offline-workflow-v1"

    def next_step(self, state: dict[str, Any]) -> dict[str, Any]:
        if state["missing"]:
            return {"final": "Answers are still missing; the business owner must answer these first.", "stop": True}
        if not state["drafted"]:
            return {"tool": "draft_architecture"}
        if not state["risks_assessed"]:
            return {"tool": "assess_risks"}
        return {"final": "Drafts are ready. A risk reviewer must treat every open risk before a document is produced.",
                "stop": True}


class BedrockModel:  # pragma: no cover (needs AWS credentials; not used in tests)
    name = "bedrock"

    def __init__(self, settings: Settings) -> None:
        import boto3

        self._client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        self._model_id = settings.bedrock_model_id

    def next_step(self, state: dict[str, Any]) -> dict[str, Any]:
        prompt = (
            "You guide a solution design. Reply with JSON only: {\"tool\": one of draft_architecture, assess_risks} "
            "or {\"final\": text, \"stop\": true}. Never answer questions for the user.\n" + json.dumps(state, default=str)
        )
        resp = self._client.converse(
            modelId=self._model_id,
            messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={"maxTokens": 150, "temperature": 0},
        )
        return json.loads(resp["output"]["message"]["content"][0]["text"])


def build_model(settings: Settings) -> ChatModel:
    if settings.model_provider == "bedrock":
        return BedrockModel(settings)
    return OfflineModel()

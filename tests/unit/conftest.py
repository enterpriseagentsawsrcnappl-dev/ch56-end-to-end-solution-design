import pytest

from app import tools
from app.agent import DesignAssistant
from app.config import Settings
from app.llm import OfflineModel
from app.seed import WORKED_ANSWERS, seed
from app.store import MemoryStore

ARCHITECT = "SA-001"
OWNER = "BO-001"
REVIEWER = "RR-001"


@pytest.fixture
def store():
    s = MemoryStore()
    seed(s)
    return s


@pytest.fixture
def settings():
    return Settings(model_provider="offline", max_agent_steps=5, high_volume_threshold=100000)


@pytest.fixture
def assistant(store, settings):
    return DesignAssistant(store, OfflineModel(), settings)


def answered_design(store, answers=None):
    """A design with every question answered (the worked example's answers unless overridden)."""
    design = tools.create_design(store, ARCHITECT, "Test design")
    for qid, value in {**WORKED_ANSWERS, **(answers or {})}.items():
        tools.answer_question(store, ARCHITECT, design["id"], qid, value)
    return design["id"]

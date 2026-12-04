import pytest

AMBIENT_SECRETS = (
    ("src.core.security", "JWT_SECRET"),
    ("src.agent.llm", "LLM_API_KEY"),
    ("src.db.embeddings", "LLM_API_KEY"),
    ("src.ingestion.converter", "LLM_API_KEY"),
)


@pytest.fixture(autouse=True)
def no_ambient_secrets(monkeypatch):
    for module, name in AMBIENT_SECRETS:
        monkeypatch.setattr(f"{module}.{name}", "", raising=False)

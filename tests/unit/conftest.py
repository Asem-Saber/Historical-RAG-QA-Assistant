import pytest

# Unit tests must behave the same on a developer machine with a populated .env
# and on a clean CI checkout without one. Blanking the credentials by default
# means a test that needs one has to say so, and no unit test can quietly make
# a billable API call.
AMBIENT_SECRETS = (
    ("src.core.security", "JWT_SECRET"),
    ("src.db.embeddings", "LLM_API_KEY"),
    ("src.ingestion.converter", "LLM_API_KEY"),
)


@pytest.fixture(autouse=True)
def no_ambient_secrets(monkeypatch):
    for module, name in AMBIENT_SECRETS:
        monkeypatch.setattr(f"{module}.{name}", "", raising=False)

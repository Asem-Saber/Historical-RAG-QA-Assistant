import pytest

from src.api.main import app
from src.db.session import get_db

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


@pytest.fixture(autouse=True)
def no_rate_limits(monkeypatch):
    # Otherwise the suite shares one real Redis window with the running stack
    # and starts 429ing itself partway through. test_limits.py opts back in.
    monkeypatch.setattr("src.core.limits.LIMITS_ENABLED", False)


@pytest.fixture(autouse=True)
def no_live_database(monkeypatch):
    def refuse():
        raise AssertionError(
            "a unit test tried to open a real database session; use the stub_db "
            "fixture. Without this guard it would quietly use your dev Postgres "
            "and only fail in CI."
        )

    monkeypatch.setattr("src.db.session.get_sessionmaker", refuse)


class NoRows:
    def scalar_one_or_none(self):
        return None

    def scalars(self):
        return self

    def all(self):
        return []

    def first(self):
        return None


class StubSession:
    def __init__(self) -> None:
        self.commits = 0
        self.flushes = 0
        self.rows: dict[str, object] = {}

    async def get(self, model, primary_key):
        return self.rows.get(primary_key)

    async def execute(self, *args, **kwargs):
        return NoRows()

    def add(self, instance) -> None:
        pass

    async def commit(self) -> None:
        self.commits += 1

    async def flush(self) -> None:
        self.flushes += 1

    async def rollback(self) -> None:
        pass


@pytest.fixture
def stub_db():
    # Keeps the unit suite off a live Postgres: no route may open a real session.
    session = StubSession()
    app.dependency_overrides[get_db] = lambda: session
    yield session
    app.dependency_overrides.pop(get_db, None)

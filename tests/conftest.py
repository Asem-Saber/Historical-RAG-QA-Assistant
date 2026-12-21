import pytest


@pytest.fixture(autouse=True)
def no_rate_limits(monkeypatch):
    # Otherwise the suite shares one real Redis window with the running stack
    # and starts 429ing itself partway through — registration allows ten an
    # hour, far fewer than the suite needs. test_limits.py opts back in.
    monkeypatch.setattr("src.core.limits.LIMITS_ENABLED", False)

import uuid

import pytest

from src.db.models import User


def _handle() -> str:
    return uuid.uuid4().hex[:12]


@pytest.fixture
def signup():
    # Registration also demands a username and a first name, and the username
    # is unique case-insensitively, so every caller needs a fresh one.
    def make(**overrides) -> dict:
        name = _handle()
        return {
            "email": f"{name}@example.com",
            "username": name,
            "first_name": "Test",
            "password": "a-good-password",
            **overrides,
        }

    return make


@pytest.fixture
def new_user():
    def make(**overrides) -> User:
        name = _handle()
        return User(
            email=f"{name}@test.local",
            username=name,
            first_name="Test",
            hashed_password="x",
            **overrides,
        )

    return make

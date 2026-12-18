import pytest
from pydantic import ValidationError

from src.core.config import MAX_USERNAME_LENGTH, MIN_USERNAME_LENGTH
from src.core.schemas import RegisterRequest

VALID = {
    "email": "ada@example.com",
    "username": "ada",
    "first_name": "Ada",
    "last_name": "Lovelace",
    "password": "a-good-password",
}


def signup(**overrides):
    return RegisterRequest(**{**VALID, **overrides})


def test_a_complete_signup_is_accepted():
    request = signup()
    assert request.username == "ada"
    assert request.first_name == "Ada"
    assert request.last_name == "Lovelace"


def test_a_mononym_needs_no_last_name():
    assert signup(last_name=None).last_name is None


def test_a_blank_last_name_is_stored_as_absent():
    assert signup(last_name="   ").last_name is None


def test_surrounding_whitespace_is_trimmed():
    request = signup(username="  ada  ", first_name=" Ada ", last_name=" Lovelace ")
    assert (request.username, request.first_name, request.last_name) == (
        "ada",
        "Ada",
        "Lovelace",
    )


def test_a_first_name_is_required():
    with pytest.raises(ValidationError):
        signup(first_name="   ")


@pytest.mark.parametrize(
    "username",
    ["ad", "a" * (MAX_USERNAME_LENGTH + 1), "ada lovelace", "ada@home", ".ada", "_ada"],
)
def test_unusable_usernames_are_rejected(username):
    with pytest.raises(ValidationError):
        signup(username=username)


@pytest.mark.parametrize(
    "username", ["ada", "ada.lovelace", "ada_1815", "ada-l", "A" * MIN_USERNAME_LENGTH]
)
def test_ordinary_usernames_are_accepted(username):
    assert signup(username=username).username == username


def test_a_short_password_is_still_rejected():
    with pytest.raises(ValidationError):
        signup(password="short")

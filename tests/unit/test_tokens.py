import json

import pytest
from fakeredis import FakeAsyncRedis

from src.core import tokens
from src.core.tokens import (
    RefreshRejected,
    StoreUnavailable,
    is_revoked,
    issue,
    retire,
    revoke_family,
    revoke_user,
    rotate,
)


class Unreachable:
    def pipeline(self):
        raise ConnectionError("redis is down")

    async def get(self, *args, **kwargs):
        raise ConnectionError("redis is down")

    async def set(self, *args, **kwargs):
        raise ConnectionError("redis is down")


@pytest.fixture
def store(monkeypatch):
    client = FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(tokens, "get_client", lambda: client)
    return client


@pytest.fixture
def broken(monkeypatch):
    monkeypatch.setattr(tokens, "get_client", Unreachable)


async def test_issue_opens_a_family(store):
    held = await issue("user-1")

    assert held.user_id == "user-1"
    assert held.family
    assert await store.get(tokens._held(held.family)) == tokens._digest(held.token)


async def test_the_raw_token_is_never_stored(store):
    held = await issue("user-1")

    assert held.token not in str(await store.keys("*"))
    body = json.loads(await store.get(tokens._record(tokens._digest(held.token))))
    assert body["user_id"] == "user-1"


async def test_rotation_keeps_the_family_and_changes_the_token(store):
    first = await issue("user-1")
    second = await rotate(first.token)

    assert second.family == first.family
    assert second.user_id == "user-1"
    assert second.token != first.token


async def test_a_rotated_token_stops_working(store):
    first = await issue("user-1")
    await rotate(first.token)

    with pytest.raises(RefreshRejected):
        await rotate(first.token)


async def test_replaying_a_spent_token_kills_the_whole_family(store):
    first = await issue("user-1")
    second = await rotate(first.token)

    with pytest.raises(RefreshRejected):
        await rotate(first.token)

    assert await is_revoked("user-1", first.family, 0)
    with pytest.raises(RefreshRejected):
        await rotate(second.token)


async def test_an_unknown_token_is_rejected(store):
    with pytest.raises(RefreshRejected):
        await rotate("never-issued")


async def test_a_fresh_session_is_not_revoked(store):
    held = await issue("user-1")

    assert not await is_revoked("user-1", held.family, tokens._now())


async def test_revoking_a_family_blocks_its_access_tokens(store):
    held = await issue("user-1")
    await revoke_family(held.family)

    assert await is_revoked("user-1", held.family, tokens._now())


async def test_revoking_a_family_leaves_other_families_alone(store):
    mine = await issue("user-1")
    other = await issue("user-1")
    await revoke_family(mine.family)

    assert await is_revoked("user-1", mine.family, tokens._now())
    assert not await is_revoked("user-1", other.family, tokens._now())


async def test_retire_revokes_the_family_behind_a_live_token(store):
    held = await issue("user-1")
    await retire(held.token)

    assert await is_revoked("user-1", held.family, tokens._now())


async def test_retire_still_works_on_a_spent_token(store):
    first = await issue("user-1")
    await rotate(first.token)
    await retire(first.token)

    assert await is_revoked("user-1", first.family, tokens._now())


async def test_revoking_a_user_blocks_every_earlier_token(store):
    held = await issue("user-1")
    issued_at = tokens._now()
    await revoke_user("user-1")

    assert await is_revoked("user-1", held.family, issued_at)


async def test_revoking_a_user_leaves_other_users_alone(store):
    mine = await issue("user-1")
    theirs = await issue("user-2")
    await revoke_user("user-1")

    assert await is_revoked("user-1", mine.family, tokens._now())
    assert not await is_revoked("user-2", theirs.family, tokens._now())


async def test_a_token_minted_after_a_user_revocation_still_works(store):
    await revoke_user("user-1")
    cutoff = int(await store.get(tokens._dead_user("user-1")))
    held = await issue("user-1")

    assert not await is_revoked("user-1", held.family, cutoff)


async def test_revoking_a_user_also_kills_their_refresh_chain(store):
    held = await issue("user-1")
    await revoke_user("user-1")

    with pytest.raises(RefreshRejected):
        await rotate(held.token)


async def test_the_check_fails_open_when_redis_is_down(broken):
    assert not await is_revoked("user-1", "fam-1", 0)


async def test_the_check_can_be_asked_to_fail_closed(broken):
    with pytest.raises(StoreUnavailable):
        await is_revoked("user-1", "fam-1", 0, fail_open=False)


async def test_refresh_fails_closed_when_redis_is_down(broken):
    with pytest.raises(StoreUnavailable):
        await rotate("anything")


async def test_issue_fails_closed_when_redis_is_down(broken):
    with pytest.raises(StoreUnavailable):
        await issue("user-1")


async def test_revoking_never_raises_when_redis_is_down(broken):
    await revoke_family("fam-1")
    await revoke_user("user-1")
    await retire("anything")

import json

import pytest

from src.api.routes import documents as route
from src.api.sse import HEARTBEAT


class Stop(Exception):
    pass


def parse(frame: str) -> tuple[str, dict]:
    name, data = frame.strip().splitlines()
    return name.removeprefix("event: "), json.loads(data.removeprefix("data: "))


@pytest.fixture(autouse=True)
def fast_polling(monkeypatch):
    monkeypatch.setattr(route, "EVENTS_POLL_SECONDS", 0)
    monkeypatch.setattr(route, "EVENTS_HEARTBEAT_SECONDS", 3600)


@pytest.fixture
def poll(monkeypatch):
    def install(*states):
        queue = list(states)

        async def status_rows(user_id):
            if not queue:
                raise Stop
            return queue.pop(0)

        monkeypatch.setattr(route, "status_rows", status_rows)

    return install


async def drain(user_id: str = "u1") -> list[str]:
    frames: list[str] = []
    try:
        async for frame in route.document_event_stream(user_id):
            frames.append(frame)
    except Stop:
        pass
    return frames


async def test_the_full_state_arrives_on_connect(poll):
    poll({"d1": ("Pending", 0, None), "d2": ("Ready", 7, None)})

    events = [parse(frame) for frame in await drain()]

    assert [name for name, _ in events] == ["status", "status"]
    assert events[0][1] == {
        "document_id": "d1",
        "status": "Pending",
        "chunk_count": 0,
        "error_message": None,
    }
    assert events[1][1]["chunk_count"] == 7


async def test_an_unchanged_document_is_not_resent(poll):
    poll(
        {"d1": ("Pending", 0, None)},
        {"d1": ("Pending", 0, None)},
        {"d1": ("Ready", 4, None)},
    )

    events = [parse(frame) for frame in await drain()]

    assert [payload["status"] for _, payload in events] == ["Pending", "Ready"]


async def test_a_failure_carries_its_message(poll):
    poll({"d1": ("Failed", 0, "parse blew up")})

    _, payload = parse((await drain())[0])

    assert payload["status"] == "Failed"
    assert payload["error_message"] == "parse blew up"


async def test_a_vanished_document_becomes_a_deleted_event(poll):
    poll({"d1": ("Ready", 2, None)}, {})

    events = [parse(frame) for frame in await drain()]

    assert events[-1] == ("deleted", {"document_id": "d1"})


async def test_a_quiet_stream_still_sends_a_heartbeat(poll, monkeypatch):
    monkeypatch.setattr(route, "EVENTS_HEARTBEAT_SECONDS", 0)
    poll({})

    assert await drain() == [HEARTBEAT]


async def test_the_heartbeat_is_a_comment_not_an_event():
    assert HEARTBEAT.startswith(":")
    assert HEARTBEAT.endswith("\n\n")

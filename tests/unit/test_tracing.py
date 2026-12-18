import re

import pytest

from src.core import tracing


class Exploding:
    def update(self, **fields):
        raise AttributeError("no such field")

    def end(self):
        raise RuntimeError("already ended")


class Refusing:
    def start_as_current_observation(self, **kwargs):
        raise RuntimeError("transport down")

    def start_observation(self, **kwargs):
        raise RuntimeError("transport down")


@pytest.fixture(autouse=True)
def no_client(monkeypatch):
    monkeypatch.setattr(tracing, "_client", None)
    monkeypatch.setattr(tracing, "ENABLED", False)


def test_span_yields_the_null_handle_when_tracing_is_off():
    with tracing.span("retrieve") as handle:
        assert handle is tracing.NULL


def test_the_body_of_a_span_still_runs_when_tracing_is_off():
    ran = []
    with tracing.span("retrieve"):
        ran.append(1)
    assert ran == [1]


def test_attributes_is_transparent_when_tracing_is_off():
    ran = []
    with tracing.attributes(user_id="u1", session_id="s1"):
        ran.append(1)
    assert ran == [1]


def test_open_span_returns_the_null_handle_when_tracing_is_off():
    assert tracing.open_span("completion") is tracing.NULL


def test_recording_on_the_null_handle_is_a_no_op():
    tracing.record(tracing.NULL, input="q", output="a", usage_details={"total": 3})
    tracing.end(tracing.NULL)


def test_a_handle_that_rejects_a_field_does_not_reach_the_caller():
    tracing.record(Exploding(), model="gpt-4o-mini")


def test_a_handle_that_fails_to_end_does_not_reach_the_caller():
    tracing.end(Exploding())


def test_a_client_that_cannot_open_a_span_falls_back_to_null(monkeypatch):
    monkeypatch.setattr(tracing, "_client", Refusing())
    with tracing.span("retrieve") as handle:
        assert handle is tracing.NULL
    assert tracing.open_span("completion") is tracing.NULL


def test_a_new_trace_id_is_a_valid_otel_trace_id():
    trace_id = tracing.new_trace_id()
    assert re.fullmatch(r"[0-9a-f]{32}", trace_id)
    assert int(trace_id, 16) != 0


def test_trace_ids_do_not_repeat():
    assert len({tracing.new_trace_id() for _ in range(100)}) == 100


def test_unset_fields_are_dropped_before_they_reach_langfuse():
    assert tracing._set({"input": "q", "metadata": None, "model": ""}) == {
        "input": "q",
        "model": "",
    }


def test_setup_is_skipped_while_tracing_is_disabled(monkeypatch):
    def forbidden(**kwargs):
        raise AssertionError("the client must not be built when tracing is off")

    monkeypatch.setattr(tracing, "Langfuse", forbidden)
    tracing.setup_tracing("quire-api")
    assert tracing._client is None


def test_a_client_that_will_not_start_leaves_tracing_off(monkeypatch):
    monkeypatch.setattr(tracing, "ENABLED", True)
    monkeypatch.setattr(
        tracing, "Langfuse", lambda **kwargs: (_ for _ in ()).throw(RuntimeError("no"))
    )
    tracing.setup_tracing("quire-api")
    assert tracing._client is None
    with tracing.span("retrieve") as handle:
        assert handle is tracing.NULL


def test_setup_names_the_service_for_opentelemetry(monkeypatch):
    built = {}
    monkeypatch.delenv("OTEL_SERVICE_NAME", raising=False)
    monkeypatch.setattr(tracing, "ENABLED", True)
    monkeypatch.setattr(tracing, "Langfuse", lambda **kwargs: built.update(kwargs))
    tracing.setup_tracing("quire-probe")
    assert tracing.os.environ["OTEL_SERVICE_NAME"] == "quire-probe"
    assert built["release"] == tracing.API_VERSION
    assert built["flush_interval"] == tracing.TRACING_FLUSH_INTERVAL


def test_shutdown_is_safe_when_nothing_was_started():
    tracing.shutdown_tracing()
    assert tracing._client is None


def test_shutdown_clears_the_client_even_when_it_raises(monkeypatch):
    class Stuck:
        def shutdown(self):
            raise RuntimeError("exporter wedged")

    monkeypatch.setattr(tracing, "_client", Stuck())
    tracing.shutdown_tracing()
    assert tracing._client is None

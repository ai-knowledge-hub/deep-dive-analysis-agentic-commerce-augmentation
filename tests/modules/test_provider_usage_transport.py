"""Provider metadata is observational evidence; model text cannot price itself."""

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
import requests

from shared.llm.clients.openrouter import OpenRouterConfig, OpenRouterLLMClient
from shared.provider_usage import observe_provider_usage


def provider_response(*, charge=0.125, identity="gen-observed", content="answer"):
    return {
        "id": identity,
        "model": "provider/observed-model",
        "usage": {
            "cost": charge,
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "total_tokens": 15,
        },
        "choices": [{"message": {"content": content}}],
    }


def client():
    return OpenRouterLLMClient(
        OpenRouterConfig(api_key="private-api-key", model="provider/requested-model")
    )


def wire(monkeypatch, body, *, status=200):
    def response(*args, **kwargs):
        return SimpleNamespace(
            status_code=status, text="private-error-body", json=lambda **kwargs: body
        )

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", response)


def test_start_precedes_dispatch_and_model_content_cannot_supply_cost(monkeypatch):
    observations = []
    body = provider_response(
        content='{"usage":{"cost":999},"api_key":"private-model-secret"}'
    )

    def dispatch(*args, **kwargs):
        assert observations[0][0] == "start"
        return SimpleNamespace(status_code=200, json=lambda **kwargs: body)

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", dispatch)
    with observe_provider_usage(lambda kind, **data: observations.append((kind, data))):
        assert (
            client().generate("private prompt")
            == body["choices"][0]["message"]["content"]
        )
    start, settlement = observations
    assert start[1]["call_id"] == settlement[1]["call_id"]
    assert len(start[1]["request_hash"]) == 64
    assert start[1]["requested_model"] == "provider/requested-model"
    assert settlement[1]["observation"]["charge"] == "0.125"
    assert settlement[1]["observation"]["total_tokens"] == 15
    assert "private" not in str(observations)


@pytest.mark.parametrize(
    "charge",
    [
        None,
        True,
        False,
        -1,
        float("nan"),
        float("inf"),
        "NaN",
        "1e1000",
        "1e-1000",
        {},
        [],
    ],
)
def test_unreported_or_invalid_charge_is_unknown_not_zero(monkeypatch, charge):
    wire(monkeypatch, provider_response(charge=charge))
    events = []
    with observe_provider_usage(lambda kind, **data: events.append((kind, data))):
        assert client().chat([{"role": "user", "content": "question"}]) == "answer"
    assert events[-1][1]["observation"]["charge"] is None


@pytest.mark.parametrize(
    "charge", [0, 0.0, "0", "-0.0", 0.000001, "0.000000000000000001"]
)
def test_explicit_free_or_small_charges_are_preserved(monkeypatch, charge):
    wire(monkeypatch, provider_response(charge=charge))
    events = []
    with observe_provider_usage(lambda kind, **data: events.append((kind, data))):
        assert client().generate_with_tools("question", []) == {"text": "answer"}
    expected = "0" if charge in [0, 0.0, "0", "-0.0"] else str(charge)
    if charge == 0.000001:
        expected = "0.000001"
    assert events[-1][1]["observation"]["charge"] == expected
    assert [kind for kind, _ in events] == ["start", "settle"]


@pytest.mark.parametrize("identity", [None, "", "x" * 201, "bad\nidentity"])
def test_charge_without_valid_provider_identity_stays_unknown(monkeypatch, identity):
    wire(monkeypatch, provider_response(identity=identity))
    events = []
    with observe_provider_usage(lambda kind, **data: events.append((kind, data))):
        client().generate("question")
    assert events[-1][1]["observation"]["charge"] is None


def test_start_storage_failure_prevents_network_dispatch_and_scope_is_reset(
    monkeypatch,
):
    monkeypatch.setattr(
        "shared.llm.clients.openrouter.requests.post",
        lambda *a, **k: pytest.fail("unrecorded request dispatched"),
    )

    def reject(*args, **kwargs):
        raise RuntimeError("storage unavailable")

    with pytest.raises(RuntimeError, match="storage unavailable"):
        with observe_provider_usage(reject):
            client().generate("question")
    wire(monkeypatch, provider_response())
    assert client().generate("outside an approved action") == "answer"


def test_paid_response_survives_invalid_model_content(monkeypatch):
    body = provider_response()
    body["choices"] = [None]
    wire(monkeypatch, body)
    events = []
    with pytest.raises(AttributeError):
        with observe_provider_usage(lambda kind, **data: events.append((kind, data))):
            client().generate("question")
    assert [kind for kind, _ in events] == ["start", "settle"]
    assert events[-1][1]["observation"]["charge"] == "0.125"


def test_settlement_storage_failure_is_not_replaced_with_unknown(monkeypatch):
    wire(monkeypatch, provider_response())
    events = []

    def reject_settlement(kind, **data):
        events.append((kind, data))
        if kind == "settle":
            raise RuntimeError("usage commit failed")

    with pytest.raises(RuntimeError, match="usage commit failed"):
        with observe_provider_usage(reject_settlement):
            client().generate("question")
    assert [kind for kind, _ in events] == ["start", "settle"]
    assert events[-1][1]["observation"]["charge"] == "0.125"


@pytest.mark.parametrize("failure", ["transport", "http", "decode"])
def test_failed_requests_retain_unknown_cost_without_sensitive_errors(
    monkeypatch, failure
):
    events = []

    def dispatch(*args, **kwargs):
        if failure == "transport":
            raise requests.Timeout("private-request-secret")

        def decode(**kwargs):
            raise ValueError("private-response-secret")

        return SimpleNamespace(
            status_code=503 if failure == "http" else 200,
            text="private-error-secret",
            json=decode,
        )

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", dispatch)
    with pytest.raises((requests.RequestException, ValueError)):
        with observe_provider_usage(lambda kind, **data: events.append((kind, data))):
            client().generate("private-prompt-secret")
    assert events[-1][1]["observation"]["charge"] is None
    assert "secret" not in str(events)


def test_concurrent_and_nested_capture_has_no_ambient_scope_leak(monkeypatch):
    wire(monkeypatch, provider_response())

    def capture(index):
        events = []
        with observe_provider_usage(lambda kind, **data: events.append((kind, data))):
            with observe_provider_usage(None):
                client().generate("excluded nested request")
            client().generate(f"private prompt {index}")
        return events

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(capture, range(2)))
    assert all(
        [kind for kind, _ in events] == ["start", "settle"] for events in results
    )
    assert results[0][0][1]["call_id"] != results[1][0][1]["call_id"]


def test_provider_json_decimal_precision_is_not_lost_in_float_conversion(monkeypatch):
    response = requests.Response()
    response.status_code = 200
    response._content = b'{"id":"gen-exact","usage":{"cost":0.123456789123456789},"choices":[{"message":{"content":"answer"}}]}'
    monkeypatch.setattr(
        "shared.llm.clients.openrouter.requests.post", lambda *a, **k: response
    )
    events = []
    with observe_provider_usage(lambda kind, **data: events.append((kind, data))):
        assert client().generate("question") == "answer"
    assert events[-1][1]["observation"]["charge"] == "0.123456789123456789"


def test_http_error_body_cannot_leak_into_runtime_error_text(monkeypatch):
    wire(monkeypatch, None, status=401)
    with pytest.raises(requests.HTTPError) as error:
        client().generate("question")
    assert "401" in str(error.value) and "private" not in str(error.value)

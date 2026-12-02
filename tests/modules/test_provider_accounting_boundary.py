"""Provider substitution must not substitute cost units, evidence or authority."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
from types import SimpleNamespace

import pytest

from domain.workflow.model_usage import (
    AccountingCapabilities,
    ModelRequest,
    ModelUsage,
    reported_total,
)
from shared.llm.accounting import model_request, observe_model_usage
from shared.llm.openrouter_accounting import (
    LegacyOpenRouterAccounting,
    legacy_observation,
    normalize_usage,
)
from shared.llm.clients.openai import OpenAIConfig, OpenAILLMClient
from tests.modules.test_provider_usage_transport import provider_response


class Ledger:
    def __init__(self, provider, unit, *, reported=True, estimated=False):
        self.capabilities = AccountingCapabilities(
            provider,
            unit,
            reported_charges=reported,
            estimated_charges=estimated,
        )
        self.events = []

    def require_provider(self, provider):
        if provider != self.capabilities.provider:
            raise ValueError("Unsupported provider")

    def admit(self, request, **context):
        self.events.append(("start", request, context["call_id"]))

    def settle(self, *, call_id, usage):
        self.events.append(("settle", usage, call_id))


def request(provider="provider-a", unit="USD"):
    return ModelRequest(
        provider, unit, "model-a", hashlib.sha256(b"synthetic").hexdigest()
    )


def observation(provider="provider-a", unit="USD", **overrides):
    return ModelUsage(
        **{
            "provider": provider,
            "unit": unit,
            "outcome": "response",
            "provider_request_id": "response-a",
            "amount": "0.125",
            "amount_basis": "reported",
            **overrides,
        }
    )


@pytest.mark.parametrize(
    "provider,unit", [("provider-a", "USD"), ("provider-b", "credits")]
)
def test_same_request_pipeline_with_different_provider_and_no_counter_api(
    provider, unit
):
    ledger = Ledger(provider, unit)
    with observe_model_usage(ledger):
        with model_request(request(provider, unit)) as call:
            assert [e[0] for e in ledger.events] == ["start"]
            call.response(observation(provider, unit))
    assert [e[0] for e in ledger.events] == ["start", "settle"]
    assert ledger.events[0][2] == ledger.events[1][2]
    assert (
        reported_total([ledger.events[1][1]], provider=provider, unit=unit) == "0.125"
    )


@pytest.mark.parametrize(
    "provider,unit", [("provider-b", "USD"), ("provider-a", "credits")]
)
def test_provider_or_unit_substitution_blocks_before_dispatch(provider, unit):
    ledger = Ledger("provider-a", "USD")
    with observe_model_usage(ledger), pytest.raises(ValueError):
        with model_request(request(provider, unit)):
            pytest.fail("Unsupported request dispatched")
    assert not ledger.events


@pytest.mark.parametrize(
    "provider,unit", [("provider-b", "USD"), ("provider-a", "credits")]
)
def test_response_cannot_change_admitted_provider_or_unit(provider, unit):
    ledger = Ledger("provider-a", "USD")
    with observe_model_usage(ledger), pytest.raises(ValueError):
        with model_request(request()) as call:
            call.response(observation(provider, unit))
    # Already dispatched work remains an unknown cost, never free.
    assert ledger.events[-1][1].amount is None
    assert ledger.events[-1][1].outcome == "request_failed"


@pytest.mark.parametrize("basis,amount", [("estimated", "0.125"), ("unknown", None)])
def test_estimated_and_unknown_costs_cannot_become_actual_spend(basis, amount):
    usage = observation(amount=amount, amount_basis=basis)
    assert reported_total([usage], provider="provider-a", unit="USD") is None
    native = replace(usage, provider="openrouter", unit="openrouter_credits")
    if basis == "estimated":
        with pytest.raises(ValueError, match="estimated"):
            legacy_observation(native)
    else:
        assert legacy_observation(native)["charge"] is None


@pytest.mark.parametrize("reverse", [False, True])
def test_unknown_cost_cannot_hide_another_unit_in_the_same_total(reverse):
    rows = [
        observation(amount=None, amount_basis="unknown"),
        observation(unit="credits"),
    ]
    with pytest.raises(ValueError, match="one provider and unit"):
        reported_total(
            rows[::-1] if reverse else rows, provider="provider-a", unit="USD"
        )


def test_zero_is_explicit_and_high_precision_totals_are_exact():
    assert (
        reported_total([observation(amount="0")], provider="provider-a", unit="USD")
        == "0"
    )
    rows = [observation(amount="999999999.123456789123456789")] * 100
    assert (
        reported_total(rows, provider="provider-a", unit="USD")
        == "99999999912.345678912345678900"
    )


def test_duplicate_settlement_is_rejected_without_overwriting_original_charge():
    ledger = Ledger("provider-a", "USD")
    with observe_model_usage(ledger):
        with model_request(request()) as call:
            call.response(observation())
            with pytest.raises(ValueError, match="already settled"):
                call.response(observation(amount="0"))
    assert len(ledger.events) == 2 and ledger.events[-1][1].amount == "0.125"


@pytest.mark.parametrize(
    "field,value",
    [
        ("amount", "NaN"),
        ("amount", "-1"),
        ("amount_basis", "billed"),
        ("input_tokens", True),
        ("output_tokens", -1),
        ("provider_request_id", None),
        ("provider", "private\nsecret"),
        ("unit", ""),
    ],
)
def test_invalid_normalized_evidence_is_rejected(field, value):
    with pytest.raises(ValueError):
        observation(**{field: value})


def test_legacy_codec_preserves_exact_fields_and_wire_precision():
    body = provider_response(charge="0.123456789123456789")
    body["usage"]["is_byok"] = False
    normalized = normalize_usage(body, outcome="response")
    legacy = legacy_observation(normalized)
    assert legacy == {
        "provider_request_id": "gen-observed",
        "observed_model": "provider/observed-model",
        "charge": "0.123456789123456789",
        "upstream_inference_cost": None,
        "is_byok": False,
        "prompt_tokens": 10,
        "completion_tokens": 5,
        "total_tokens": 15,
        "outcome": "response",
    }
    assert "choices" not in legacy


@pytest.mark.parametrize("recorder_present", [False, True])
def test_openai_cannot_escape_enrolled_openrouter_budget(monkeypatch, recorder_present):
    monkeypatch.setattr(
        "shared.llm.clients.openai.requests.post",
        lambda *a, **k: pytest.fail("Uncovered provider dispatched"),
    )
    client = OpenAILLMClient(OpenAIConfig(api_key="synthetic-private-key"))
    with (
        observe_model_usage(
            LegacyOpenRouterAccounting(
                (lambda *a, **k: None) if recorder_present else None,
                budget_enrolled=True,
            )
        ),
        pytest.raises(ValueError, match="does not cover"),
    ):
        client.generate("private prompt")


@pytest.mark.parametrize(
    "provider", ["openai", "anthropic", "claude", "gemini", "gemini_cli", "gemini-cli"]
)
@pytest.mark.parametrize("explicit_provider", [False, True])
def test_unenrolled_recorder_preserves_configured_provider_selection(
    monkeypatch, provider, explicit_provider
):
    from shared.llm import clients

    selected = []
    marker = object()

    def construct(name):
        selected.append(name)
        return marker

    for name in (
        "get_openai_client",
        "get_anthropic_client",
        "_get_gemini_client",
        "_get_gemini_cli_client",
    ):
        monkeypatch.setattr(clients, name, lambda name=name: construct(name))
    monkeypatch.setattr(
        clients, "get_openrouter_client", lambda: pytest.fail("Provider was replaced")
    )
    monkeypatch.setattr(
        clients, "get_settings", lambda: SimpleNamespace(llm_provider=provider)
    )
    with observe_model_usage(
        LegacyOpenRouterAccounting(lambda *a, **k: pytest.fail("False router usage"))
    ):
        assert clients.get_llm_client(provider if explicit_provider else None) is marker
    expected = {
        "openai": "get_openai_client",
        "anthropic": "get_anthropic_client",
        "claude": "get_anthropic_client",
        "gemini": "_get_gemini_client",
        "gemini_cli": "_get_gemini_cli_client",
        "gemini-cli": "_get_gemini_cli_client",
    }
    assert selected == [expected[provider]]


@pytest.mark.parametrize(
    "provider,unit", [("openai", "USD"), ("openrouter", "USD")]
)
def test_unenrolled_legacy_ledger_cannot_record_another_provider_or_unit(provider, unit):
    events = []
    with (
        observe_model_usage(LegacyOpenRouterAccounting(lambda *a, **k: events.append(a))),
        pytest.raises(ValueError, match="provider and unit|requested provider"),
    ):
        with model_request(request(provider, unit)):
            pytest.fail("Unsupported accounting request dispatched")
    assert events == []


def test_settlement_failure_does_not_overwrite_cost_or_repeat_transport():
    ledger = Ledger("provider-a", "USD")

    def fail(**kwargs):
        ledger.events.append(("settle", kwargs["usage"], kwargs["call_id"]))
        raise RuntimeError("storage unavailable")

    ledger.settle = fail
    dispatches = []
    with observe_model_usage(ledger), pytest.raises(RuntimeError):
        with model_request(request()) as call:
            dispatches.append(1)
            call.response(observation())
    assert dispatches == [1]
    assert [e[0] for e in ledger.events] == ["start", "settle"]
    assert ledger.events[-1][1].amount == "0.125"


def test_provider_scopes_are_isolated_across_nested_and_concurrent_work():
    def run(index):
        provider = f"provider-{index}"
        ledger = Ledger(provider, "USD")
        with observe_model_usage(ledger):
            with observe_model_usage(None):
                with model_request(request("excluded")):
                    pass
            with model_request(request(provider)) as call:
                call.response(observation(provider))
        return ledger

    with ThreadPoolExecutor(max_workers=2) as pool:
        ledgers = list(pool.map(run, range(2)))
    assert all(len(ledger.events) == 2 for ledger in ledgers)
    assert ledgers[0].events[0][2] != ledgers[1].events[0][2]


def test_unavailable_evidence_capability_cannot_claim_reported_charge():
    ledger = Ledger("provider-a", "USD", reported=False)
    with (
        observe_model_usage(ledger),
        pytest.raises(ValueError, match="does not support"),
    ):
        with model_request(request()) as call:
            call.response(observation())
    assert ledger.events[-1][1].amount_basis == "unknown"


def test_adapter_freezes_host_scope_and_never_accepts_scope_from_model_content():
    from infrastructure.llm.provider_accounting import OpenRouterAccountingAdapter

    starts, settlements = [], []
    store = SimpleNamespace(
        get_budget_declaration=lambda **_: None,
        get_budget_policy=lambda **_: None,
        start_request=lambda **kw: starts.append(kw),
        settle_request=lambda **kw: settlements.append(kw),
    )
    scope = {
        "tenant_id": "tenant-a",
        "workflow_id": "workflow-a",
        "action_id": "action-a",
        "execution_id": "effect-a",
    }
    sink = OpenRouterAccountingAdapter().bind(
        store=store, scope=scope, lock_token="lease-a"
    )
    scope["tenant_id"] = "tenant-b"
    with observe_model_usage(sink):
        with model_request(request("openrouter", "openrouter_credits")) as call:
            body = provider_response(
                content='{"tenant_id":"tenant-b","usage":{"cost":999}}'
            )
            call.response(normalize_usage(body, outcome="response"))
    assert starts[0]["tenant_id"] == settlements[0]["tenant_id"] == "tenant-a"
    assert settlements[0]["observation"]["charge"] == "0.125"


def test_upstream_amount_has_separate_unit_and_cannot_be_relabelled():
    body = provider_response()
    body["usage"]["cost_details"] = {"upstream_inference_cost": "0.05"}
    usage = normalize_usage(body, outcome="response")
    assert usage.upstream_amount == "0.05"
    assert usage.upstream_unit == "openrouter_upstream_cost"
    assert legacy_observation(usage)["upstream_inference_cost"] == "0.05"
    with pytest.raises(ValueError, match="another unit"):
        legacy_observation(replace(usage, upstream_unit="other_unit"))
    with pytest.raises(ValueError, match="own unit"):
        replace(usage, upstream_unit=None)

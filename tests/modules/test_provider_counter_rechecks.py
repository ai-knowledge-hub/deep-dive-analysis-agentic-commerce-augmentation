"""A pending counter permits bounded read checks, never extra inference."""

import pytest
import requests

from domain.workflow.provider_errors import (
    ProviderBudgetBlocked,
    ProviderCounterMismatch,
    ProviderCounterPending,
    ProviderMetadataUnavailable,
    ProviderSessionUnavailable,
)
from shared.provider_usage import observe_provider_usage, openrouter_request
from shared.llm.session_scope import session_provider_scope
from shared.llm.clients.openrouter import OpenRouterConfig, OpenRouterLLMClient


@pytest.mark.parametrize(
    "pending,admitted", [(0, True), (1, True), (3, True), (4, False), (8, False)]
)
def test_bounded_metadata_checks_before_one_admission(monkeypatch, pending, admitted):
    sleeps, reads, starts, dispatches, settlements = [], [], [], [], []
    monkeypatch.setattr("shared.provider_usage.time.sleep", sleeps.append)

    def record(operation, **data):
        if operation == "start":
            starts.append(data)
            if len(starts) <= pending:
                raise ProviderCounterPending("counter pending")
        else:
            settlements.append(data)

    def metadata():
        reads.append(1)
        return {"read": len(reads)}

    with observe_provider_usage(
        record, budget_policy_reader=lambda _: {}, budget_enrolled=True
    ):
        if admitted:
            with openrouter_request({"model": "provider/model"}, read_budget=metadata):
                dispatches.append(1)
        else:
            with pytest.raises(ProviderCounterPending):
                with openrouter_request(
                    {"model": "provider/model"}, read_budget=metadata
                ):
                    pytest.fail("unreconciled counter dispatched")
    expected = min(pending + 1, 4)
    assert len(reads) == len(starts) == expected
    assert len(sleeps) == expected - 1 and sum(sleeps) <= 2.5
    assert len(dispatches) == len(settlements) == int(admitted)
    assert len({s["call_id"] for s in starts}) == 1


@pytest.mark.parametrize(
    "failure",
    [ProviderCounterMismatch, ProviderBudgetBlocked, ValueError, RuntimeError],
)
def test_nonpending_admission_failure_never_retries(monkeypatch, failure):
    starts, reads = [], []
    monkeypatch.setattr(
        "shared.provider_usage.time.sleep",
        lambda _: pytest.fail("nonpending error retried"),
    )

    def record(operation, **_):
        starts.append(operation)
        raise failure("blocked")

    with observe_provider_usage(record, budget_policy_reader=lambda _: {}):
        with pytest.raises(failure):
            with openrouter_request(
                {"model": "provider/model"}, read_budget=lambda: reads.append(1)
            ):
                pytest.fail("blocked dispatch")
    assert starts == ["start"] and reads == [1]


def test_policy_is_rechecked_before_each_metadata_read(monkeypatch):
    policies, reads, starts = [], [], []
    monkeypatch.setattr("shared.provider_usage.time.sleep", lambda _: None)

    def policy(_):
        policies.append(1)
        if len(policies) > 1:
            raise ValueError("budget sealed")
        return {}

    def record(operation, **_):
        starts.append(operation)
        raise ProviderCounterPending("counter pending")

    with observe_provider_usage(record, budget_policy_reader=policy):
        with pytest.raises(ValueError, match="sealed"):
            with openrouter_request(
                {"model": "provider/model"}, read_budget=lambda: reads.append(1)
            ):
                pytest.fail("sealed dispatch")
    assert len(policies) == 2 and reads == [1] and starts == ["start"]


def test_paid_transport_failure_is_never_retried(monkeypatch):
    events, reads, posts = [], [], []
    monkeypatch.setattr(
        "shared.provider_usage.time.sleep",
        lambda _: pytest.fail("paid request retried"),
    )
    with observe_provider_usage(
        lambda op, **_: events.append(op), budget_policy_reader=lambda _: {}
    ):
        with pytest.raises(requests.Timeout):
            with openrouter_request(
                {"model": "provider/model"}, read_budget=lambda: reads.append(1)
            ):
                posts.append(1)
                raise requests.Timeout("synthetic timeout")
    assert reads == posts == [1] and events == ["start", "settle"]


def test_metadata_failure_is_not_retried_or_dispatched(monkeypatch):
    reads = []
    monkeypatch.setattr(
        "shared.provider_usage.time.sleep",
        lambda _: pytest.fail("metadata failure retried"),
    )

    def metadata():
        reads.append(1)
        raise ProviderMetadataUnavailable("unavailable")

    with observe_provider_usage(
        lambda *a, **k: pytest.fail("metadata failure admitted"),
        budget_policy_reader=lambda _: {},
    ):
        with pytest.raises(ProviderMetadataUnavailable):
            with openrouter_request({"model": "provider/model"}, read_budget=metadata):
                pytest.fail("metadata failure dispatched")
    assert reads == [1]


def test_revoked_session_cannot_read_metadata_again_or_fall_back(monkeypatch):
    active = [True]
    gets = []
    starts = []
    monkeypatch.setattr(
        "shared.provider_usage.time.sleep", lambda _: active.__setitem__(0, False)
    )
    monkeypatch.setattr(
        "shared.llm.clients.openrouter.read_key_budget", lambda _: gets.append(1)
    )
    monkeypatch.setattr(
        "shared.llm.clients.openrouter.requests.post",
        lambda *a, **kw: pytest.fail("revoked session dispatched"),
    )

    def credentials():
        if not active[0]:
            raise ValueError("session revoked")
        return {"api_key": "synthetic-session-key", "model": "provider/model"}

    def record(operation, **_):
        starts.append(operation)
        raise ProviderCounterPending("counter pending")

    client = OpenRouterLLMClient(OpenRouterConfig(api_key="synthetic-platform-key"))
    with (
        session_provider_scope(credentials),
        observe_provider_usage(record, budget_policy_reader=lambda _: {}),
    ):
        with pytest.raises(ProviderSessionUnavailable):
            client.generate("private prompt")
    assert gets == [1] and starts == ["start"]

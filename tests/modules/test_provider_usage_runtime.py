"""Exercise accounting through real creation, approval, effect and read boundaries."""

from concurrent.futures import ThreadPoolExecutor
import json
import hashlib
import sqlite3
from types import SimpleNamespace

import pytest
import requests

from api.runtime_composition import default_runtime, default_worker
from application.services.agent_runtime.runtime import AgentRuntimeError
from application.services.agent_runtime.capabilities import CapabilityExecutionError
from infrastructure.db.core.connection import get_connection
from shared.llm.clients.openrouter import OpenRouterConfig, OpenRouterLLMClient
from shared.provider_usage import openrouter_observation
from tests.modules.test_operator_workspace import (
    workspace_api as workspace_api,
    prepare,
    confirm as confirm_creation,
)
from tests.modules.test_phase2_pilot_recovery import supervised_run, approve_first
from tests.modules.test_provider_usage_transport import provider_response
from tests.test_operator_conversation_api import TENANT, _post, _run


@pytest.fixture
def accounted_run(workspace_api, monkeypatch):
    client, deps, run, action = supervised_run(workspace_api)
    approve_first(client, run, action)
    llm = OpenRouterLLMClient(
        OpenRouterConfig(api_key="private-api-key", model="provider/requested-model")
    )
    calls = []

    def execute(bodies, *, fail_capability=False, during_response=None):
        def dispatch(*args, **kwargs):
            # A real, scope-checked start row has committed before transport.
            row = (
                get_connection()
                .execute("SELECT * FROM provider_usage_requests ORDER BY rowid DESC")
                .fetchone()
            )
            assert (
                row is not None
                and row["workflow_id"] == run["id"]
                and row["action_id"] == action["id"]
            )
            assert not get_connection().in_transaction
            calls.append(row["call_id"])
            body = bodies[len(calls) - 1]
            if isinstance(body, Exception):
                raise body
            if during_response:
                during_response()
            return SimpleNamespace(status_code=200, json=lambda **kwargs: body)

        monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", dispatch)

        def capability(**kwargs):
            for _ in bodies:
                llm.generate("private-prompt-secret")
            if fail_capability:
                raise RuntimeError("capability failed after paid requests")
            return {"snapshot_version": 1, "status": "frozen"}

        monkeypatch.setattr(
            "application.services.agent_runtime.runtime.execute_capability", capability
        )
        return default_runtime(deps).step_once(run_id=run["id"], user_id="scheduler")

    return client, deps, run, action, calls, execute


def summary(deps, run, **kwargs):
    return deps.provider_usage.get_summary(
        tenant_id=TENANT, workflow_id=run["id"], **kwargs
    )


@pytest.mark.parametrize("provider", ["openrouter", "openai"])
def test_real_validation_capability_preserves_unenrolled_provider_and_receipt(
    tmp_path, monkeypatch, provider
):
    from shared.config.env import get_settings
    from tests.modules.test_approval_effect_authorization import (
        _approve,
        _run_and_action,
    )

    deps, run, action, _ = _run_and_action(tmp_path)
    deps.clients.create_brand(brand_id="brand-a", client_id="client-a", name="Brand")
    deps.clients.create_product(
        product_id="product-a", brand_id="brand-a", name="Product"
    )
    experiment = deps.experiments.create_experiment(
        client_id="client-a", product_id="product-a", name="Validation"
    )
    candidate = deps.experiments.add_variant(
        experiment_id=experiment["id"],
        client_id="client-a",
        label="Candidate",
        variant_type="variant",
        payload={"description": "Candidate copy"},
    )
    # Bind the proposed action to real objects before issuing its exact approval.
    conn = get_connection()
    conn.execute(
        "UPDATE agent_actions SET inputs_json=? WHERE id=?",
        (
            json.dumps(
                {
                    "experiment_id": experiment["id"],
                    "variant_id": candidate["id"],
                    "provider": provider,
                }
            ),
            action["id"],
        ),
    )
    conn.commit()
    action = deps.agent_actions.get_agent_action(action_id=action["id"])
    _approve(deps, run, action)
    monkeypatch.setenv(f"{provider.upper()}_VALIDATION_API_KEY", "synthetic-key")
    get_settings.cache_clear()
    calls = []

    def dispatch(url, **kwargs):
        row = conn.execute("SELECT * FROM provider_usage_requests").fetchone()
        assert not conn.in_transaction
        if provider == "openrouter":
            assert row["action_id"] == action["id"]
        else:
            assert row is None
        calls.append(url)
        assert kwargs["headers"]["Authorization"] == "Bearer synthetic-key"
        body = provider_response(identity="gen-real-validation")
        body["choices"][0]["message"]["content"] = json.dumps(
            {
                "winner_id": candidate["id"],
                "score": 0.8,
                "confidence": 0.9,
                "evidence_strength": "moderate",
            }
        )
        return SimpleNamespace(status_code=200, json=lambda **kwargs: body)

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", dispatch)
    try:
        outcome = default_runtime(deps).step_once(
            run_id=run["id"], user_id="operator-a"
        )
    finally:
        get_settings.cache_clear()
    assert len(calls) == 1 and outcome.action["status"] == "executed"
    assert calls == [
        "https://openrouter.ai/api/v1/chat/completions"
        if provider == "openrouter"
        else "https://api.openai.com/v1/chat/completions"
    ]
    assert outcome.action["receipt_id"].startswith("validation-job:")
    job = deps.validation_jobs.get_job(job_id=outcome.action["validation_job_id"])
    assert job["status"] == "completed" and job["agent_action_id"] == action["id"]
    assert job["provider"] == provider
    effect = conn.execute(
        "SELECT status FROM approval_effect_executions WHERE execution_id=?",
        (job["approval_effect_execution_id"],),
    ).fetchone()
    assert effect["status"] == "succeeded"
    view = deps.provider_usage.get_summary(tenant_id="client-a", workflow_id=run["id"])
    if provider == "openrouter":
        assert view["observed_charge"] == "0.125"
        assert view["requests"][0]["execution_id"] == job["approval_effect_execution_id"]
    else:
        assert view["total_request_count"] == 0
        assert view["observed_charge"] is None


def scope_for(row):
    return {
        key: row[key]
        for key in ["tenant_id", "workflow_id", "action_id", "execution_id", "call_id"]
    }


def test_paid_requests_survive_restart_without_changing_effect_outputs(
    accounted_run, monkeypatch
):
    _, deps, run, action, calls, execute = accounted_run
    execute(
        [
            provider_response(charge=0.1, identity="gen-first"),
            provider_response(charge=0.2, identity="gen-second"),
        ]
    )
    observed = summary(deps, run)
    assert observed["observed_charge"] == "0.3"
    assert (
        observed["total_request_count"]
        == observed["included_reported_request_count"]
        == 2
    )
    assert observed["coverage"] == "instrumented_openrouter_requests_only"
    assert observed["hard_spend_cap_certified"] is False
    recorded = deps.agent_actions.get_agent_action(action_id=action["id"])
    assert recorded["outputs"] == {"snapshot_version": 1, "status": "frozen"}
    conn = get_connection()
    saved = [dict(row) for row in conn.execute("SELECT * FROM provider_usage_requests")]
    assert "private" not in json.dumps(saved) and "private" not in json.dumps(observed)
    assert "lock_token" not in observed["requests"][0]
    database = conn.execute("PRAGMA database_list").fetchone()[2]
    deps.set_database_path(database)
    monkeypatch.setattr(
        "shared.llm.clients.openrouter.requests.post",
        lambda *a, **k: pytest.fail("accounting repeated a provider call"),
    )
    assert summary(deps, run) == observed
    assert len(calls) == 2
    assert (
        default_worker(deps).tick_client(client_id=TENANT, user_id="scheduler")[
            "steps_executed_total"
        ]
        == 0
    )
    assert summary(deps, run) == observed
    assert recorded["status"] == "executed"
    with pytest.raises(LookupError):
        deps.provider_usage.get_summary(
            tenant_id="another-tenant", workflow_id=run["id"]
        )


@pytest.mark.parametrize(
    "outcome",
    [
        "response",
        "capability_failure",
        "transport_failure",
        "missing_usage",
        "content_failure",
        "storage_failure",
    ],
)
def test_cost_evidence_is_independent_of_capability_success(
    accounted_run, monkeypatch, outcome
):
    _, deps, run, _, calls, execute = accounted_run
    body = provider_response()
    if outcome == "missing_usage":
        del body["usage"]
    elif outcome == "content_failure":
        body["choices"] = [None]
    elif outcome == "transport_failure":
        body = requests.Timeout("private-secret")
    elif outcome == "storage_failure":

        def reject_settlement(**kwargs):
            raise RuntimeError("settlement commit failed")

        monkeypatch.setattr(deps.provider_usage, "settle_request", reject_settlement)
    if outcome in {"response", "missing_usage"}:
        execute([body])
    else:
        with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
            execute([body], fail_capability=outcome == "capability_failure")
    view = summary(deps, run)
    assert len(calls) == 1 and view["total_request_count"] == 1
    if outcome in {"response", "capability_failure", "content_failure"}:
        assert view["observed_charge"] == "0.125"
    else:
        assert view["observed_charge"] is None
        assert view["included_unreported_request_count"] == 1
    if outcome == "storage_failure":
        assert view["requests"][0]["outcome"] == "pending"
    assert "secret" not in json.dumps(view)


@pytest.mark.parametrize(
    "mutation", ["tenant_id", "workflow_id", "action_id", "execution_id", "lock_token"]
)
def test_start_cannot_substitute_effect_scope_or_ownership(
    accounted_run, monkeypatch, mutation
):
    client, deps, run, _, calls, execute = accounted_run
    # Substituted records really exist: foreign-key rejection must not be the
    # oracle for the independent effect-scope checks.
    neighbor = confirm_creation(
        client, prepare(client, experiment_id=run["experiment_id"]).json()
    ).json()
    neighbor_run = deps.agent_runs.get_agent_run(run_id=neighbor["run_id"])
    neighbor_action = deps.agent_actions.list_agent_actions(
        agent_run_id=neighbor_run["id"]
    )[0]
    approve_first(client, neighbor_run, neighbor_action)
    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability",
        lambda **kw: {"snapshot_version": 1, "status": "frozen"},
    )
    default_runtime(deps).step_once(run_id=neighbor_run["id"], user_id="scheduler")
    neighbor_effect = deps.approval_ledger.get_effect_execution_for_action(
        tenant_id=TENANT,
        workflow_id=neighbor_run["id"],
        action_id=neighbor_action["id"],
    )
    foreign = _run(deps, tenant_id="another-valid-tenant")
    substitutes = {
        "tenant_id": foreign["client_id"],
        "workflow_id": neighbor_run["id"],
        "action_id": neighbor_action["id"],
        "execution_id": neighbor_effect["execution_id"],
        "lock_token": "another-worker-token",
    }
    start = deps.provider_usage.start_request

    def substitute(**kwargs):
        kwargs[mutation] = substitutes[mutation]
        return start(**kwargs)

    monkeypatch.setattr(deps.provider_usage, "start_request", substitute)
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        execute([provider_response()])
    assert calls == []
    assert (
        get_connection()
        .execute("SELECT count(*) FROM provider_usage_requests")
        .fetchone()[0]
        == 0
    )


def test_uncommitted_business_transaction_cannot_hide_request_start(
    accounted_run, monkeypatch
):
    _, deps, run, _, calls, execute = accounted_run
    start = deps.provider_usage.start_request

    def open_transaction(**kwargs):
        conn = get_connection()
        conn.execute("BEGIN IMMEDIATE")
        try:
            return start(**kwargs)
        finally:
            conn.rollback()

    monkeypatch.setattr(deps.provider_usage, "start_request", open_transaction)
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        execute([provider_response()])
    assert not calls and summary(deps, run)["observed_charge"] is None


def test_identical_settlement_replays_but_changes_and_scope_substitution_conflict(
    accounted_run,
):
    _, deps, run, _, _, execute = accounted_run
    execute([provider_response()])
    row = dict(
        get_connection().execute("SELECT * FROM provider_usage_requests").fetchone()
    )
    observation = openrouter_observation(provider_response(), outcome="response")
    before = summary(deps, run)
    for _ in range(2):
        deps.provider_usage.settle_request(**scope_for(row), observation=observation)
    assert summary(deps, run) == before
    with pytest.raises(ValueError, match="conflicts"):
        deps.provider_usage.settle_request(
            **scope_for(row), observation={**observation, "charge": "0.25"}
        )
    with pytest.raises(ValueError, match="scope"):
        deps.provider_usage.settle_request(
            **{**scope_for(row), "tenant_id": "other"}, observation=observation
        )


def test_duplicate_provider_response_cannot_inflate_cost(accounted_run):
    _, deps, run, _, calls, execute = accounted_run
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        execute([provider_response(), provider_response()])
    view = summary(deps, run)
    assert len(calls) == 2
    assert view["observed_charge"] == "0.125"
    assert view["included_unreported_request_count"] == 1 and view["state"] == "partial"


@pytest.mark.parametrize("ownership", ["expired", "replaced"])
def test_late_observation_survives_lost_ownership_but_next_request_cannot_dispatch(
    accounted_run,
    ownership,
):
    _, deps, run, action, calls, execute = accounted_run

    def expire():
        conn = get_connection()
        if ownership == "expired":
            conn.execute(
                "UPDATE agent_runs SET lock_expires_at=datetime('now','-1 second') WHERE id=?",
                (run["id"],),
            )
        else:
            conn.execute(
                "UPDATE agent_runs SET lock_token='replacement-owner' WHERE id=?",
                (run["id"],),
            )
        conn.commit()

    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        execute(
            [provider_response(), provider_response(identity="gen-must-not-dispatch")],
            during_response=expire,
        )
    assert len(calls) == 1
    assert summary(deps, run)["observed_charge"] == "0.125"
    assert (
        get_connection()
        .execute("SELECT count(*) FROM approval_effect_executions")
        .fetchone()[0]
        == 1
    )
    assert all(
        row["status"] == "proposed"
        for row in deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[1:]
    )
    assert (
        not get_connection()
        .execute(
            "SELECT 1 FROM workflow_task_results WHERE task_id=? AND validation_status='accepted'",
            (action["id"],),
        )
        .fetchone()
    )


def test_bounded_read_and_immutable_rows_do_not_claim_complete_cost(accounted_run):
    _, deps, run, _, _, execute = accounted_run
    execute(
        [
            provider_response(identity="gen-one"),
            provider_response(identity="gen-two", charge=0),
        ]
    )
    limited = summary(deps, run, limit=1)
    assert limited["state"] == "partial" and limited["has_more"]
    assert (
        limited["total_request_count"] == 2 and limited["included_request_count"] == 1
    )
    conn = get_connection()
    for table in ["provider_usage_requests", "provider_usage_observations"]:
        for operation in [
            f"DELETE FROM {table}",
            f"UPDATE {table} SET call_id=call_id",
            f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}",
        ]:
            with pytest.raises(
                sqlite3.IntegrityError,
                match="immutable|durable|exact active effect scope",
            ):
                conn.execute(operation)
            conn.rollback()
    assert summary(deps, run)["observed_charge"] == "0.125"


def test_pending_usage_can_settle_after_restart_and_concurrent_delivery(
    accounted_run, monkeypatch
):
    _, deps, run, _, calls, execute = accounted_run
    settle = deps.provider_usage.settle_request
    monkeypatch.setattr(
        deps.provider_usage,
        "settle_request",
        lambda **kw: (_ for _ in ()).throw(RuntimeError("lost acknowledgement")),
    )
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        execute([provider_response()])
    row = dict(
        get_connection().execute("SELECT * FROM provider_usage_requests").fetchone()
    )
    monkeypatch.setattr(deps.provider_usage, "settle_request", settle)
    observation = openrouter_observation(provider_response(), outcome="response")
    database = get_connection().execute("PRAGMA database_list").fetchone()[2]
    deps.set_database_path(database)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(
            pool.map(
                lambda _: settle(**scope_for(row), observation=observation), range(2)
            )
        )
    assert summary(deps, run)["observed_charge"] == "0.125" and len(calls) == 1


def test_cost_question_is_scoped_host_evidence_not_a_model_price(
    accounted_run, monkeypatch
):
    client, deps, run, _, _, execute = accounted_run
    before = _post(client, run["id"], message="What did this run cost?")
    assert before.status_code == 200, before.text
    assert "unknown, not zero" in before.json()["answer"]
    execute([provider_response()])
    response = _post(client, run["id"], message="Show provider cost and tokens")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["intent"] == "show_cost" and payload["read_only"]
    assert "0.125 credits" in payload["answer"]
    assert "not the total objective cost" in payload["answer"]
    assert "hard spending cap" in payload["answer"]
    assert (
        payload["snapshot"]["provider_usage"]["requests"][0]["provider_request_id"]
        == "gen-observed"
    )
    assert (
        payload["snapshot"]["completion"]["authoritative_decision"]["status"]
        != "COMPLETE"
    )
    assert payload["command_proposal"] is None


def test_same_provider_request_cannot_be_charged_to_another_workflow(
    accounted_run, monkeypatch
):
    client, deps, run, _, _, execute = accounted_run
    execute([provider_response()])
    created = confirm_creation(
        client, prepare(client, experiment_id=run["experiment_id"]).json()
    ).json()
    neighbor = deps.agent_runs.get_agent_run(run_id=created["run_id"])
    action = deps.agent_actions.list_agent_actions(agent_run_id=neighbor["id"])[0]
    approve_first(client, neighbor, action)
    monkeypatch.setattr(
        "shared.llm.clients.openrouter.requests.post",
        lambda *a, **kw: SimpleNamespace(
            status_code=200, json=lambda **opts: provider_response()
        ),
    )

    def capability(**kwargs):
        OpenRouterLLMClient(
            OpenRouterConfig(api_key="test", model="provider/model")
        ).generate("question")
        return {"snapshot_version": 1, "status": "frozen"}

    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability", capability
    )
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        default_runtime(deps).step_once(run_id=neighbor["id"], user_id="scheduler")
    assert summary(deps, run)["observed_charge"] == "0.125"
    assert summary(deps, neighbor)["observed_charge"] is None


@pytest.mark.parametrize("phase", ["start", "settle"])
@pytest.mark.parametrize("after_commit", [False, True])
def test_commit_failure_boundaries_never_erase_paid_usage_or_dispatch_unrecorded_requests(
    accounted_run, monkeypatch, phase, after_commit
):
    _, deps, run, _, calls, execute = accounted_run
    transaction = deps.provider_usage._transaction
    entered = []

    class FailedCommit:
        def __init__(self, actual):
            self.actual = actual

        def commit(self):
            if after_commit:
                self.actual.commit()
            raise RuntimeError("commit acknowledgement lost")

        def rollback(self):
            self.actual.rollback()

    def fault_boundary():
        conn, actual = transaction()
        entered.append(len(entered) + 1)
        selected = 1 if phase == "start" else 2
        return conn, FailedCommit(actual) if len(entered) == selected else actual

    monkeypatch.setattr(deps.provider_usage, "_transaction", fault_boundary)
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        execute([provider_response()])
    view = summary(deps, run)
    assert len(calls) == (0 if phase == "start" else 1)
    assert view["total_request_count"] == (int(after_commit) if phase == "start" else 1)
    assert view["observed_charge"] == (
        "0.125" if phase == "settle" and after_commit else None
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("charge", "-1"),
        ("charge", "NaN"),
        ("charge", "0.1250"),
        ("charge", 0.125),
        ("prompt_tokens", True),
        ("total_tokens", -1),
        ("observed_model", "x" * 201),
        ("outcome", "invented"),
        ("is_byok", 1),
        ("unexpected_api_key", "private-secret"),
    ],
)
def test_store_rejects_noncanonical_or_secret_bearing_observations(
    accounted_run, field, value
):
    _, deps, run, _, _, execute = accounted_run
    execute([provider_response()])
    row = dict(
        get_connection().execute("SELECT * FROM provider_usage_requests").fetchone()
    )
    observation = {
        **openrouter_observation(provider_response(), outcome="response"),
        field: value,
    }
    before = summary(deps, run)
    with pytest.raises(ValueError):
        deps.provider_usage.settle_request(**scope_for(row), observation=observation)
    assert summary(deps, run) == before


def test_byok_upstream_cost_is_separate_from_router_account_charge(accounted_run):
    _, deps, run, _, _, execute = accounted_run
    body = provider_response(charge=0.1)
    body["usage"].update(is_byok=True, cost_details={"upstream_inference_cost": 0.7})
    execute([body])
    view = summary(deps, run)
    assert view["observed_charge"] == "0.1"
    assert view["requests"][0]["upstream_inference_cost"] == "0.7"
    assert view["observed_token_counts"] == {
        "prompt_tokens": 10,
        "completion_tokens": 5,
        "total_tokens": 15,
    }


def test_corrupt_cost_evidence_is_unavailable_not_a_false_total(accounted_run):
    client, deps, run, _, _, execute = accounted_run
    execute([provider_response()])
    conn = get_connection()
    conn.execute("DROP TRIGGER provider_usage_observation_no_update")
    conn.execute("PRAGMA ignore_check_constraints = ON")
    conn.execute(
        "UPDATE provider_usage_observations SET observation_json=json_set(observation_json,'$.charge','0')"
    )
    conn.commit()
    with pytest.raises(ValueError, match="integrity"):
        summary(deps, run)
    response = _post(client, run["id"], message="Show provider costs")
    assert response.status_code == 200, response.text
    assert response.json()["snapshot"]["provider_usage"]["observed_charge"] is None
    assert response.json()["freshness"]["data_state"] == "unavailable"
    assert "unknown, not zero" in response.json()["answer"]


def test_replace_through_provider_identity_cannot_rewrite_another_observation(
    accounted_run,
):
    _, deps, run, _, _, execute = accounted_run
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        execute([provider_response(), provider_response()])
    conn = get_connection()
    original = dict(
        conn.execute("SELECT * FROM provider_usage_observations").fetchone()
    )
    pending = conn.execute(
        "SELECT request.* FROM provider_usage_requests request LEFT JOIN provider_usage_observations observation USING(call_id) WHERE observation.call_id IS NULL"
    ).fetchone()
    payload = json.dumps(
        {**json.loads(original["observation_json"]), "charge": "0.001"},
        sort_keys=True,
        separators=(",", ":"),
    )
    # Every identity, hash and relationship is valid. REPLACE would otherwise
    # delete the first row via the separate provider-ID unique constraint.
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        conn.execute(
            """INSERT OR REPLACE INTO provider_usage_observations
               (call_id,tenant_id,workflow_id,action_id,execution_id,
                provider_request_id,observation_json,observation_hash,observed_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                pending["call_id"],
                original["tenant_id"],
                original["workflow_id"],
                original["action_id"],
                original["execution_id"],
                original["provider_request_id"],
                payload,
                hashlib.sha256(payload.encode()).hexdigest(),
                original["observed_at"],
            ),
        )
    conn.rollback()
    assert (
        dict(conn.execute("SELECT * FROM provider_usage_observations").fetchone())
        == original
    )
    assert summary(deps, run)["observed_charge"] == "0.125"

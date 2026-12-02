"""Budget acceptance must reject uncertainty rather than certify a spend cap."""

from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import sqlite3
from threading import Barrier, Event
from types import SimpleNamespace

import pytest
import requests

from api.runtime_composition import default_runtime
from application.services.agent_runtime.runtime import AgentRuntimeError
from application.services.agent_runtime.capabilities import CapabilityExecutionError
from domain.workflow.provider_budget import key_blockers, verify_charges
import infrastructure.db.agent.provider_budget as provider_budget
from infrastructure.db.core.connection import get_connection
from shared.llm.clients.openrouter import OpenRouterConfig, OpenRouterLLMClient
from shared.llm.openrouter_budget import read_key_budget
from tests.modules.test_operator_workspace import (
    workspace_api as workspace_api,
    prepare,
    confirm as create_run,
)
from tests.modules.test_phase2_pilot_recovery import supervised_run, approve_first
from tests.modules.test_provider_usage_transport import provider_response
from tests.test_operator_conversation_api import TENANT, _post


KEY = "synthetic-private-acceptance-key"
FINGERPRINT = hashlib.sha256(KEY.encode()).hexdigest()


def snapshot(*, usage="0", **overrides):
    return {
        "contract": "openrouter-key-budget.v1",
        "credential_fingerprint": FINGERPRINT,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "limit": "5",
        "limit_remaining": str(Decimal("5") - Decimal(usage)),
        "usage": usage,
        "byok_usage": "0",
        "limit_reset": None,
        "include_byok_in_limit": True,
        "is_management_key": False,
        "is_provisioning_key": False,
        "expires_at": None,
        **overrides,
    }


def http_metadata(evidence, *, status=200):
    data = {
        key: value
        for key, value in evidence.items()
        if key not in {"contract", "credential_fingerprint", "observed_at"}
    }
    # Provider-owned fields outside the whitelist must never enter evidence.
    data.update(label="private-provider-label", organization_id="private-org")
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps({"data": data}).encode()
    response._content_consumed = True
    return response


@pytest.fixture
def budgeted_run(workspace_api, monkeypatch, request):
    client, deps, run, action = supervised_run(workspace_api)
    credit_only = getattr(request, "param", False)
    declaration = provider_budget.declare_budget(
        tenant_id=TENANT,
        workflow_id=run["id"],
        ceiling="5",
        snapshot=snapshot(include_byok_in_limit=not credit_only),
        credit_only=credit_only,
    )
    approve_first(client, run, action)
    state = {"usage": Decimal(0), "metadata": None, "posts": [], "gets": []}
    if credit_only:
        state["metadata"] = {"include_byok_in_limit": False}
    llm = OpenRouterLLMClient(OpenRouterConfig(api_key=KEY, model="provider/model"))

    def metadata(*args, **kwargs):
        assert args[0] == "https://openrouter.ai/api/v1/key"
        assert kwargs["allow_redirects"] is False and kwargs["stream"] is True
        state["gets"].append(args[0])
        return http_metadata(
            snapshot(usage=str(state["usage"]), **(state["metadata"] or {}))
        )

    monkeypatch.setattr("shared.llm.openrouter_budget.requests.get", metadata)

    def unexpected_inference(*args, **kwargs):
        state["posts"].append("unexpected-transport")
        pytest.fail("Provider inference escaped the test's explicit transport stub")

    monkeypatch.setattr(
        "shared.llm.clients.openrouter.requests.post", unexpected_inference
    )

    def execute(bodies, *, after_response=None):
        queue = iter(bodies)

        def dispatch(*args, **kwargs):
            # Count the transport attempt before inspecting our durable oracle:
            # a broken guard must not look safe because this assertion failed.
            state["posts"].append("transport-attempt")
            conn = get_connection()
            request = conn.execute(
                "SELECT * FROM provider_usage_requests ORDER BY rowid DESC"
            ).fetchone()
            check = conn.execute(
                "SELECT * FROM provider_budget_checks WHERE observation_id=?",
                (request["budget_observation_id"],),
            ).fetchone()
            assert check["call_id"] == request["call_id"] and not conn.in_transaction
            state["posts"][-1] = request["call_id"]
            body = next(queue)
            if isinstance(body, Exception):
                raise body
            charge = body.get("usage", {}).get("cost")
            if charge is not None:
                state["usage"] += Decimal(str(charge))
            if after_response:
                after_response()
            return SimpleNamespace(status_code=200, json=lambda **kwargs: body)

        def capability(**kwargs):
            for _ in bodies:
                llm.generate("private prompt")
            return {"snapshot_version": 1, "status": "frozen"}

        monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", dispatch)
        monkeypatch.setattr(
            "application.services.agent_runtime.runtime.execute_capability", capability
        )
        return default_runtime(deps).step_once(run_id=run["id"], user_id="scheduler")

    return client, deps, run, action, declaration, state, llm, execute


def paid(*, charge="0.125", identity="gen-paid", byok=False):
    body = provider_response(charge=charge, identity=identity)
    body["usage"]["is_byok"] = byok
    return body


def terminal(deps, run, *, status="failed"):
    deps.agent_runs.update_agent_run(run_id=run["id"], status=status)


def test_successful_budget_outcome_is_durable_scoped_and_not_completion(
    budgeted_run, monkeypatch
):
    client, deps, run, _, declaration, state, _, execute = budgeted_run
    execute(
        [paid(charge="0.1", identity="gen-one"), paid(charge="0.2", identity="gen-two")]
    )
    terminal(deps, run)
    outcome = provider_budget.seal_budget(
        tenant_id=TENANT, workflow_id=run["id"], snapshot=snapshot(usage="0.3")
    )
    assert outcome["request_charge"] == outcome["provider_key_usage"] == "0.3"
    assert outcome["ceiling"] == "5" and outcome["request_count"] == 2
    assert outcome["status"] == "recorded_within_declared_ceiling"
    assert outcome["hard_spend_cap_certified"] is False
    assert outcome["phase2_exit_certified"] is False
    saved = provider_budget.get_summary(tenant_id=TENANT, workflow_id=run["id"])
    assert saved["declaration"] == declaration and saved["state"] == "sealed"
    assert "private" not in json.dumps(saved)
    assert len(state["posts"]) == len(state["gets"]) == 2
    database = get_connection().execute("PRAGMA database_list").fetchone()[2]
    deps.set_database_path(database)
    monkeypatch.setattr(
        "shared.llm.clients.openrouter.requests.get",
        lambda *a, **k: pytest.fail("read replay used network"),
    )
    assert provider_budget.get_summary(tenant_id=TENANT, workflow_id=run["id"]) == saved
    assert (
        provider_budget.seal_budget(
            tenant_id=TENANT, workflow_id=run["id"], snapshot=snapshot(usage="0.3")
        )
        == outcome
    )
    with pytest.raises(LookupError):
        provider_budget.get_summary(tenant_id="another-tenant", workflow_id=run["id"])
    response = _post(client, run["id"], message="Show provider costs")
    assert response.status_code == 200, response.text
    assert "Predeclared OpenRouter ceiling: 5 credits" in response.json()["answer"]
    assert response.json()["snapshot"]["provider_usage"]["budget"]["state"] == "sealed"
    assert (
        response.json()["snapshot"]["completion"]["authoritative_decision"]["status"]
        != "COMPLETE"
    )


@pytest.mark.parametrize(
    "field,value,blocker",
    [
        ("limit", None, "provider_key_is_uncapped"),
        ("limit", "6", "provider_key_limit_exceeds_declaration"),
        ("limit_reset", "daily", "provider_key_budget_resets"),
        ("include_byok_in_limit", False, "provider_key_excludes_byok_from_limit"),
        ("byok_usage", "0.01", "external_byok_cost_is_unverified"),
        (
            "is_management_key",
            True,
            "management_credentials_are_not_execution_credentials",
        ),
        (
            "is_provisioning_key",
            True,
            "management_credentials_are_not_execution_credentials",
        ),
        ("limit_remaining", "4", "provider_key_counters_do_not_reconcile"),
        ("expires_at", "2000-01-01T00:00:00Z", "provider_key_has_expired"),
    ],
)
def test_invalid_provider_caps_block_before_inference(
    budgeted_run, field, value, blocker
):
    _, _, run, _, _, state, _, execute = budgeted_run
    state["metadata"] = {field: value}
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        execute([paid()])
    assert not state["posts"]
    assert (
        get_connection()
        .execute(
            "SELECT count(*) FROM provider_usage_requests WHERE workflow_id=?",
            (run["id"],),
        )
        .fetchone()[0]
        == 0
    )
    assert (
        get_connection()
        .execute("SELECT count(*) FROM provider_budget_checks")
        .fetchone()[0]
        == 0
    )
    assert blocker in key_blockers(snapshot(**{field: value}), ceiling="5")


def test_wrong_runtime_credential_cannot_even_fetch_budget_metadata(
    budgeted_run, monkeypatch
):
    _, deps, run, _, _, state, _, _ = budgeted_run
    wrong = OpenRouterLLMClient(
        OpenRouterConfig(api_key="different-secret", model="provider/model")
    )
    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability",
        lambda **kw: wrong.generate("prompt"),
    )
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        default_runtime(deps).step_once(run_id=run["id"], user_id="scheduler")
    assert not state["gets"] and not state["posts"]


@pytest.mark.parametrize("kind", ["missing", "transport", "byok", "unknown_byok"])
def test_unresolved_charge_blocks_the_next_request_and_final_outcome(
    budgeted_run, kind
):
    _, deps, run, _, _, state, _, execute = budgeted_run
    body = paid()
    if kind == "missing":
        body["usage"].pop("cost")
    if kind == "byok":
        body["usage"]["is_byok"] = True
    if kind == "unknown_byok":
        body["usage"].pop("is_byok")
    if kind == "transport":
        body = requests.Timeout("private-error")
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        execute([body, paid(identity="gen-forbidden")])
    assert len(state["posts"]) == 1
    terminal(deps, run, status="failed")
    with pytest.raises(ValueError):
        provider_budget.seal_budget(
            tenant_id=TENANT,
            workflow_id=run["id"],
            snapshot=snapshot(usage=str(state["usage"])),
        )
    assert (
        not get_connection()
        .execute("SELECT 1 FROM provider_budget_outcomes")
        .fetchone()
    )


@pytest.mark.parametrize("usage", ["0.1", "0.125000000000000001", "0.125"])
def test_counter_tolerance_never_accepts_an_overrun(budgeted_run, usage):
    _, deps, run, _, _, _, _, execute = budgeted_run
    execute([paid()])
    terminal(deps, run)
    if usage == "0.1":
        with pytest.raises(ValueError, match="reconcile"):
            provider_budget.seal_budget(
                tenant_id=TENANT, workflow_id=run["id"], snapshot=snapshot(usage=usage)
            )
    else:
        outcome = provider_budget.seal_budget(
            tenant_id=TENANT, workflow_id=run["id"], snapshot=snapshot(usage=usage)
        )
        assert outcome["request_charge"] == "0.125"
    observed = {
        "has_more": False,
        "total_request_count": 1,
        "included_unreported_request_count": 0,
        "observed_charge": "5.000000000000000001",
        "requests": [{"is_byok": False}],
    }
    with pytest.raises(ValueError, match="exceed"):
        verify_charges(observed, ceiling="5", provider_usage="5")


def test_provider_overshoot_is_retained_but_cannot_be_certified(budgeted_run):
    _, deps, run, _, _, state, _, execute = budgeted_run
    execute([paid(charge="5.0001")])
    terminal(deps, run)
    usage = deps.provider_usage.get_summary(tenant_id=TENANT, workflow_id=run["id"])
    assert usage["observed_charge"] == "5.0001" and len(state["posts"]) == 1
    with pytest.raises(ValueError):
        provider_budget.seal_budget(
            tenant_id=TENANT,
            workflow_id=run["id"],
            snapshot=snapshot(usage="5.0001", limit_remaining="0"),
        )


def test_unknown_or_changed_key_cap_cannot_be_filled_by_model_content(
    budgeted_run, monkeypatch
):
    _, _, _, _, _, state, _, execute = budgeted_run
    monkeypatch.setattr(
        "shared.llm.openrouter_budget.requests.get",
        lambda *a, **kw: http_metadata(snapshot(), status=401),
    )
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        execute([paid()])
    assert not state["posts"]


def test_stale_budget_check_cannot_commit_a_request(budgeted_run, monkeypatch):
    _, _, _, _, _, state, _, execute = budgeted_run
    original = read_key_budget

    def stale(key):
        record = original(key)
        record["observed_at"] = (
            datetime.now(timezone.utc) - timedelta(minutes=2)
        ).isoformat()
        return record

    monkeypatch.setattr("shared.llm.clients.openrouter.read_key_budget", stale)
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        execute([paid()])
    assert not state["posts"]


@pytest.mark.parametrize("writer", ["argument_drop", "old_sql"])
def test_old_request_writer_cannot_skip_budget_checkpoint(
    budgeted_run, monkeypatch, writer
):
    _, deps, _, _, _, state, _, execute = budgeted_run
    start = deps.provider_usage.start_request

    def legacy(**kwargs):
        kwargs.pop("credential_fingerprint", None)
        kwargs.pop("budget_snapshot", None)
        if writer == "old_sql":
            conn = get_connection()
            try:
                conn.execute(
                    """INSERT INTO provider_usage_requests
                       (call_id,tenant_id,workflow_id,action_id,execution_id,requested_model,request_hash,lease_token_hash,started_at)
                       VALUES (?,?,?,?,?,?,?,?,?)""",
                    tuple(
                        kwargs[key]
                        for key in (
                            "call_id",
                            "tenant_id",
                            "workflow_id",
                            "action_id",
                            "execution_id",
                            "requested_model",
                            "request_hash",
                        )
                    )
                    + (
                        hashlib.sha256(kwargs["lock_token"].encode()).hexdigest(),
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            return
        return start(**kwargs)

    monkeypatch.setattr(deps.provider_usage, "start_request", legacy)
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        execute([paid()])
    assert not state["posts"]


def test_concurrent_requests_cannot_spend_behind_an_unsettled_start(
    budgeted_run, monkeypatch
):
    _, deps, run, _, _, state, llm, _ = budgeted_run
    together, release = Barrier(2), Event()

    def metadata(*args, **kw):
        together.wait(timeout=5)
        return http_metadata(snapshot())

    def dispatch(*args, **kw):
        state["posts"].append("sent")
        assert release.wait(timeout=5)
        return SimpleNamespace(status_code=200, json=lambda **kw: paid())

    monkeypatch.setattr("shared.llm.openrouter_budget.requests.get", metadata)
    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", dispatch)

    def capability(**kw):
        def generate():
            try:
                return llm.generate("prompt")
            except (ValueError, sqlite3.Error):
                release.set()
                return "blocked"

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(copy_context().run, generate) for _ in range(2)]
            assert sorted(f.result(timeout=10) for f in futures) == [
                "answer",
                "blocked",
            ]
        return {"snapshot_version": 1, "status": "frozen"}

    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability", capability
    )
    default_runtime(deps).step_once(run_id=run["id"], user_id="scheduler")
    assert len(state["posts"]) == 1
    assert (
        get_connection()
        .execute("SELECT count(*) FROM provider_budget_checks")
        .fetchone()[0]
        == 1
    )


def test_declaration_cannot_rebind_raise_or_reuse_a_key(budgeted_run):
    client, _, run, _, declaration, _, _, _ = budgeted_run
    assert (
        provider_budget.declare_budget(
            tenant_id=TENANT, workflow_id=run["id"], ceiling="5", snapshot=snapshot()
        )
        == declaration
    )
    for ceiling, key in [("6", FINGERPRINT), ("5", "a" * 64)]:
        with pytest.raises(ValueError, match="widened or rebound"):
            provider_budget.declare_budget(
                tenant_id=TENANT,
                workflow_id=run["id"],
                ceiling=ceiling,
                snapshot=snapshot(credential_fingerprint=key),
            )
    neighbor = create_run(
        client, prepare(client, experiment_id=run["experiment_id"]).json()
    ).json()
    with pytest.raises(sqlite3.IntegrityError):
        provider_budget.declare_budget(
            tenant_id=TENANT,
            workflow_id=neighbor["run_id"],
            ceiling="5",
            snapshot=snapshot(),
        )


def test_seal_requires_quiescence_and_blocks_later_dispatch(budgeted_run, monkeypatch):
    _, deps, run, action, _, state, _, execute = budgeted_run
    execute([paid()])
    with pytest.raises(sqlite3.IntegrityError, match="quiescent"):
        provider_budget.seal_budget(
            tenant_id=TENANT, workflow_id=run["id"], snapshot=snapshot(usage="0.125")
        )
    terminal(deps, run)
    provider_budget.seal_budget(
        tenant_id=TENANT, workflow_id=run["id"], snapshot=snapshot(usage="0.125")
    )
    with pytest.raises(ValueError, match="sealed"):
        deps.provider_usage.get_budget_policy(
            tenant_id=TENANT, workflow_id=run["id"], credential_fingerprint=FINGERPRINT
        )
    assert len(state["posts"]) == 1
    conn = get_connection()
    for table in (
        "provider_budget_declarations",
        "provider_budget_checks",
        "provider_budget_outcomes",
    ):
        for command in (
            f"UPDATE {table} SET workflow_id=workflow_id",
            f"DELETE FROM {table}",
            f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}",
        ):
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(command)
            conn.rollback()


@pytest.mark.parametrize("after_commit", [False, True])
def test_declaration_commit_faults_leave_one_durable_truth(
    workspace_api, monkeypatch, after_commit
):
    client, deps, run, action = supervised_run(workspace_api)
    fault_commits(monkeypatch, after_commit)
    with pytest.raises(RuntimeError):
        provider_budget.declare_budget(
            tenant_id=TENANT, workflow_id=run["id"], ceiling="5", snapshot=snapshot()
        )
    assert (
        provider_budget.get_summary(tenant_id=TENANT, workflow_id=run["id"]) is not None
    ) is after_commit
    assert not get_connection().in_transaction


@pytest.mark.parametrize("after_commit", [False, True])
def test_outcome_commit_faults_do_not_erase_charge_or_duplicate_seal(
    budgeted_run, monkeypatch, after_commit
):
    _, deps, run, _, _, state, _, execute = budgeted_run
    execute([paid()])
    terminal(deps, run)
    fault_commits(monkeypatch, after_commit)
    with pytest.raises(RuntimeError):
        provider_budget.seal_budget(
            tenant_id=TENANT, workflow_id=run["id"], snapshot=snapshot(usage="0.125")
        )
    assert (
        bool(
            provider_budget.get_summary(tenant_id=TENANT, workflow_id=run["id"])[
                "outcome"
            ]
        )
        is after_commit
    )
    assert (
        deps.provider_usage.get_summary(tenant_id=TENANT, workflow_id=run["id"])[
            "observed_charge"
        ]
        == "0.125"
    )
    assert len(state["posts"]) == 1 and not get_connection().in_transaction


def fault_commits(monkeypatch, after_commit, module=provider_budget):
    transaction = module._transaction

    class Fault:
        def __init__(self, actual):
            self.actual = actual

        def commit(self):
            if after_commit:
                self.actual.commit()
            raise RuntimeError("acknowledgement lost")

        def rollback(self):
            self.actual.rollback()

    def faulty():
        conn, actual = transaction()
        return conn, Fault(actual)

    monkeypatch.setattr(module, "_transaction", faulty)


@pytest.mark.parametrize("after_commit", [False, True])
def test_request_and_budget_checkpoint_commit_together(
    budgeted_run, monkeypatch, after_commit
):
    _, deps, _, _, _, state, _, execute = budgeted_run
    fault_commits(monkeypatch, after_commit, module=deps.provider_usage)
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        execute([paid()])
    conn = get_connection()
    assert conn.execute("SELECT count(*) FROM provider_budget_checks").fetchone()[
        0
    ] == int(after_commit)
    assert conn.execute("SELECT count(*) FROM provider_usage_requests").fetchone()[
        0
    ] == int(after_commit)
    assert not state["posts"] and not conn.in_transaction


def test_audit_limit_blocks_before_creating_unverifiable_requests(
    budgeted_run, monkeypatch
):
    _, _, _, _, _, state, _, execute = budgeted_run
    monkeypatch.setattr(provider_budget, "MAX_BUDGET_REQUESTS", 2)
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        execute(
            [paid(identity="gen-1"), paid(identity="gen-2"), paid(identity="gen-3")]
        )
    assert len(state["posts"]) == 2
    assert (
        get_connection()
        .execute("SELECT count(*) FROM provider_budget_checks")
        .fetchone()[0]
        == 2
    )


def test_declaration_loses_to_effect_start_without_erasing_that_effect(
    workspace_api, monkeypatch
):
    client, deps, run, action = supervised_run(workspace_api)
    approve_first(client, run, action)
    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability",
        lambda **kw: {"snapshot_version": 1, "status": "frozen"},
    )
    default_runtime(deps).step_once(run_id=run["id"], user_id="scheduler")
    before = dict(
        get_connection().execute("SELECT * FROM approval_effect_executions").fetchone()
    )
    with pytest.raises(sqlite3.IntegrityError):
        provider_budget.declare_budget(
            tenant_id=TENANT, workflow_id=run["id"], ceiling="5", snapshot=snapshot()
        )
    assert (
        dict(
            get_connection()
            .execute("SELECT * FROM approval_effect_executions")
            .fetchone()
        )
        == before
    )
    assert (
        not get_connection()
        .execute("SELECT 1 FROM provider_budget_declarations")
        .fetchone()
    )


def test_two_fresh_runs_cannot_concurrently_claim_one_dedicated_key(workspace_api):
    client, _, run, _ = supervised_run(workspace_api)
    neighbor = create_run(
        client, prepare(client, experiment_id=run["experiment_id"]).json()
    ).json()
    together = Barrier(2)

    def declare(run_id):
        together.wait(timeout=5)
        try:
            provider_budget.declare_budget(
                tenant_id=TENANT, workflow_id=run_id, ceiling="5", snapshot=snapshot()
            )
            return "declared"
        except sqlite3.IntegrityError:
            return "blocked"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(declare, [run["id"], neighbor["run_id"]])) == [
            "blocked",
            "declared",
        ]
    assert (
        get_connection()
        .execute("SELECT count(*) FROM provider_budget_declarations")
        .fetchone()[0]
        == 1
    )


def test_corrupted_budget_evidence_is_unavailable_and_never_zero(budgeted_run):
    client, deps, run, _, _, _, _, execute = budgeted_run
    execute([paid()])
    conn = get_connection()
    conn.execute("DROP TRIGGER provider_budget_declaration_no_update")
    conn.execute(
        "UPDATE provider_budget_declarations SET declaration_hash=?", ("0" * 64,)
    )
    conn.commit()
    with pytest.raises(ValueError, match="integrity"):
        provider_budget.get_summary(tenant_id=TENANT, workflow_id=run["id"])
    response = _post(client, run["id"], message="Show provider cost")
    assert response.status_code == 200, response.text
    assert response.json()["snapshot"]["provider_usage"]["observed_charge"] is None
    assert "unknown, not zero" in response.json()["answer"]


@pytest.mark.parametrize(
    "field,value", [("tenant_id", "another-tenant"), ("workflow_id", "another-run")]
)
def test_budget_policy_reads_cannot_substitute_scope(budgeted_run, field, value):
    client, deps, run, _, _, _, _, _ = budgeted_run
    error = LookupError
    if field == "tenant_id":
        deps.clients.create_client(client_id=value, name="Another valid tenant")
    else:
        neighbor = create_run(
            client, prepare(client, experiment_id=run["experiment_id"]).json()
        ).json()
        value = neighbor["run_id"]
        error = ValueError
        assert (
            deps.provider_usage.get_budget_policy(
                tenant_id=TENANT, workflow_id=value, credential_fingerprint="b" * 64
            )
            is None
        )
    with pytest.raises(error):
        deps.provider_usage.get_budget_policy(
            **{
                "tenant_id": TENANT,
                "workflow_id": run["id"],
                "credential_fingerprint": FINGERPRINT,
                field: value,
            }
        )


def test_an_unenrolled_governed_run_cannot_spend_another_runs_reserved_key(
    budgeted_run, monkeypatch
):
    client, deps, run, _, _, state, llm, _ = budgeted_run
    created = create_run(
        client, prepare(client, experiment_id=run["experiment_id"]).json()
    ).json()
    neighbor = deps.agent_runs.get_agent_run(run_id=created["run_id"])
    action = deps.agent_actions.list_agent_actions(agent_run_id=neighbor["id"])[0]
    approve_first(client, neighbor, action)
    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability",
        lambda **kw: llm.generate("must not dispatch"),
    )
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        default_runtime(deps).step_once(run_id=neighbor["id"], user_id="scheduler")
    assert not state["gets"] and not state["posts"]
    assert (
        not get_connection()
        .execute(
            "SELECT 1 FROM provider_usage_requests WHERE workflow_id=?",
            (neighbor["id"],),
        )
        .fetchone()
    )


def test_sql_key_scope_cannot_be_bypassed_by_an_unenrolled_request_writer(
    budgeted_run, monkeypatch
):
    client, deps, run, _, _, state, llm, _ = budgeted_run
    created = create_run(
        client, prepare(client, experiment_id=run["experiment_id"]).json()
    ).json()
    neighbor = deps.agent_runs.get_agent_run(run_id=created["run_id"])
    action = deps.agent_actions.list_agent_actions(agent_run_id=neighbor["id"])[0]
    approve_first(client, neighbor, action)
    # Simulate an alternate host writer bypassing both Python policy reads.
    monkeypatch.setattr(deps.provider_usage, "get_budget_policy", lambda **kw: None)
    monkeypatch.setattr(provider_budget, "get_policy", lambda **kw: None)
    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability",
        lambda **kw: llm.generate("must not dispatch"),
    )
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        default_runtime(deps).step_once(run_id=neighbor["id"], user_id="scheduler")
    assert not state["gets"] and not state["posts"]


def test_declaration_cannot_claim_a_key_with_another_runs_inflight_request(
    workspace_api, monkeypatch
):
    client, deps, run, _ = supervised_run(workspace_api)
    earlier_metadata = snapshot()
    created = create_run(
        client, prepare(client, experiment_id=run["experiment_id"]).json()
    ).json()
    neighbor = deps.agent_runs.get_agent_run(run_id=created["run_id"])
    action = deps.agent_actions.list_agent_actions(agent_run_id=neighbor["id"])[0]
    approve_first(client, neighbor, action)
    llm = OpenRouterLLMClient(OpenRouterConfig(api_key=KEY, model="provider/model"))
    attempts = []

    def dispatch(*args, **kw):
        attempts.append(True)
        # The key can still report zero usage while this valid request is in
        # flight. The write-locked declaration must consult the request ledger.
        assert (
            get_connection()
            .execute(
                "SELECT 1 FROM provider_usage_requests WHERE workflow_id=?",
                (neighbor["id"],),
            )
            .fetchone()
        )
        with pytest.raises(sqlite3.IntegrityError):
            provider_budget.declare_budget(
                tenant_id=TENANT,
                workflow_id=run["id"],
                ceiling="5",
                snapshot=earlier_metadata,
            )
        return SimpleNamespace(status_code=200, json=lambda **kw: paid())

    def capability(**kw):
        llm.generate("pre-existing authorized request")
        return {"snapshot_version": 1, "status": "frozen"}

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", dispatch)
    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability", capability
    )
    result = default_runtime(deps).step_once(run_id=neighbor["id"], user_id="scheduler")
    assert attempts == [True] and result.action["status"] == "executed"
    assert (
        not get_connection()
        .execute("SELECT 1 FROM provider_budget_declarations")
        .fetchone()
    )


def test_real_validation_uses_the_declared_key_and_preserves_exact_receipt(
    tmp_path, monkeypatch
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
        client_id="client-a", product_id="product-a", name="Budget validation"
    )
    candidate = deps.experiments.add_variant(
        experiment_id=experiment["id"],
        client_id="client-a",
        label="Candidate",
        variant_type="variant",
        payload={"description": "Candidate"},
    )
    conn = get_connection()
    conn.execute(
        "UPDATE agent_actions SET inputs_json=? WHERE id=?",
        (
            json.dumps(
                {"experiment_id": experiment["id"], "variant_id": candidate["id"]}
            ),
            action["id"],
        ),
    )
    conn.commit()
    action = deps.agent_actions.get_agent_action(action_id=action["id"])
    provider_budget.declare_budget(
        tenant_id="client-a", workflow_id=run["id"], ceiling="5", snapshot=snapshot()
    )
    _approve(deps, run, action)
    monkeypatch.setenv("OPENROUTER_VALIDATION_API_KEY", KEY)
    get_settings.cache_clear()
    monkeypatch.setattr(
        "shared.llm.openrouter_budget.requests.get",
        lambda *a, **kw: http_metadata(snapshot()),
    )
    calls = []

    def dispatch(*args, **kw):
        assert (
            conn.execute("SELECT count(*) FROM provider_budget_checks").fetchone()[0]
            == 1
        )
        calls.append(kw["headers"]["Authorization"] == "Bearer " + KEY)
        body = paid(identity="gen-budget-validation")
        body["choices"][0]["message"]["content"] = json.dumps(
            {
                "winner_id": candidate["id"],
                "score": 0.8,
                "confidence": 0.9,
                "evidence_strength": "moderate",
            }
        )
        return SimpleNamespace(status_code=200, json=lambda **kw: body)

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", dispatch)
    try:
        result = default_runtime(deps).step_once(run_id=run["id"], user_id="operator-a")
    finally:
        get_settings.cache_clear()
    assert calls == [True] and result.action["status"] == "executed"
    assert result.action["receipt_id"].startswith("validation-job:")
    assert deps.agent_runs.get_agent_run(run_id=run["id"])["status"] == "completed"
    outcome = provider_budget.seal_budget(
        tenant_id="client-a", workflow_id=run["id"], snapshot=snapshot(usage="0.125")
    )
    assert outcome["request_count"] == 1 and outcome["phase2_exit_certified"] is False


@pytest.mark.parametrize(
    "question",
    [
        "Explain this run",
        "Show evidence",
        "Recommend the next action",
        "Show provider costs",
    ],
)
def test_enrolled_chat_reads_do_not_create_untracked_model_charges(
    budgeted_run, monkeypatch, question
):
    client, _, run, _, _, state, _, _ = budgeted_run
    monkeypatch.setattr(
        "application.services.conversation.operator_gateway.OperatorConversationService._model_selection",
        lambda *a, **kw: pytest.fail("budgeted chat read called model routing"),
    )
    response = _post(client, run["id"], message=question)
    assert response.status_code == 200, response.text
    assert response.json()["read_only"] and response.json()["answer"]
    assert not state["gets"] and not state["posts"]


def test_unavailable_budget_evidence_cannot_reenable_billable_read_routing(
    budgeted_run, monkeypatch
):
    client, _, run, _, _, _, _, _ = budgeted_run
    conn = get_connection()
    conn.execute("DROP TRIGGER provider_budget_declaration_no_update")
    conn.execute(
        "UPDATE provider_budget_declarations SET declaration_hash=?", ("0" * 64,)
    )
    conn.commit()
    monkeypatch.setattr(
        "application.services.conversation.operator_gateway.OperatorConversationService._model_selection",
        lambda *a, **kw: pytest.fail("unavailable budget billed a model read"),
    )
    response = _post(client, run["id"], message="Explain this run")
    assert response.status_code == 200, response.text
    assert (
        response.json()["snapshot"]["provider_usage"]["budget_evidence_unavailable"]
        is True
    )


@pytest.mark.parametrize(
    "evidence",
    [
        snapshot(usage="0.1"),
        snapshot(limit=None, limit_remaining=None),
        snapshot(byok_usage="0.1"),
        snapshot(limit_reset="monthly"),
    ],
)
def test_baseline_must_be_unused_capped_nonresetting_and_without_byok(
    workspace_api, evidence
):
    _, _, run, _ = supervised_run(workspace_api)
    # Refresh only the host timestamp, not the deliberately invalid counters.
    evidence = {**evidence, "observed_at": datetime.now(timezone.utc).isoformat()}
    with pytest.raises(ValueError):
        provider_budget.declare_budget(
            tenant_id=TENANT, workflow_id=run["id"], ceiling="5", snapshot=evidence
        )
    assert (
        not get_connection()
        .execute("SELECT 1 FROM provider_budget_declarations")
        .fetchone()
    )

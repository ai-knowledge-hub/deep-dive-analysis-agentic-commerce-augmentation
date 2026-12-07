"""Compatibility, financial evidence and confirmed checkpoint abandonment."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import json
import sqlite3
from types import SimpleNamespace
from threading import Event

import pytest

from application.services.experiment.runner import ExperimentRunner
from infrastructure.db.core.connection import get_connection
import infrastructure.db.agent.provider_checkpoints as provider_checkpoints
from tests.modules import test_session_provider_connections as sessions
from tests.modules.test_operator_workspace import workspace_api as workspace_api
from tests.modules.test_session_provider_connections import (
    session_api as session_api,
    store as store,
)
from tests.modules.test_provider_checkpoint_recovery import (
    pending as pending,
    operation,
)
from tests.modules.test_phase2_pilot_recovery import approve_first
from tests.modules.test_provider_budget_evidence import paid
from tests.modules.test_retrieval_evidence import PRODUCT
from tests.modules.test_operator_conversation_cancel import (
    propose_cancel,
    confirm_cancel,
)


def test_new_session_run_reuses_frozen_evidence_without_opening_checkpoints(
    session_api, monkeypatch
):
    original = sessions.experiment

    def frozen(deps):
        exp = original(deps)
        ExperimentRunner(
            deps=replace(deps, run_research=lambda **_: {"insights": [PRODUCT]})
        ).freeze_retrieval_protocol(experiment_id=exp["id"], client_id=exp["client_id"])
        return deps.experiments.get_experiment(exp["id"], client_id=exp["client_id"])

    monkeypatch.setattr(sessions, "experiment", frozen)
    client, deps, connection, run, _ = sessions._new_session_run(session_api)
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    approve_first(client, run, action)
    conn = get_connection()
    before = [
        tuple(r) for r in conn.execute("SELECT * FROM experiment_retrieval_snapshots")
    ]
    assert before
    monkeypatch.setattr(
        "shared.llm.clients.openrouter.requests.post",
        lambda *_, **__: pytest.fail("Frozen evidence must not trigger inference"),
    )
    response = operation(client, run, action)
    assert response.status_code == 200, response.text
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "executed"
    )
    assert (
        conn.execute("SELECT status FROM approval_effect_executions").fetchone()[0]
        == "succeeded"
    )
    assert [
        tuple(r) for r in conn.execute("SELECT * FROM experiment_retrieval_snapshots")
    ] == before
    assert not conn.execute("SELECT 1 FROM provider_usage_requests").fetchone()
    assert not conn.execute("SELECT 1 FROM provider_checkpoint_scopes").fetchone()


@pytest.mark.parametrize(
    "fault", ["byok", "unknown_charge", "checkpoint_write", "after_checkpoint_write"]
)
def test_billing_receipt_survives_rejected_checkpoint(session_api, monkeypatch, fault):
    client, deps, connection, run, _ = sessions._new_session_run(session_api)
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    approve_first(client, run, action)
    original = provider_checkpoints.save_response
    if "checkpoint_write" in fault:

        def reject(conn, **kwargs):
            if fault == "after_checkpoint_write":
                original(conn, **kwargs)
            raise sqlite3.IntegrityError("Injected checkpoint write failure")

        monkeypatch.setattr(
            "infrastructure.db.agent.provider_checkpoints.save_response", reject
        )
    calls = []
    data = paid(charge="0.001", identity="gen-retained-bill")
    data["usage"]["is_byok"] = fault == "byok"
    if fault == "unknown_charge":
        data["usage"].pop("cost")

    def post(*args, **kwargs):
        calls.append(1)
        return SimpleNamespace(status_code=200, json=lambda **_: data)

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", post)
    result = operation(client, run, action)
    assert result.status_code == 409, result.text
    conn = get_connection()
    stored = conn.execute(
        "SELECT observation_json FROM provider_usage_observations"
    ).fetchone()
    assert stored is not None, "Checkpoint rejection must retain the provider receipt"
    receipt = json.loads(stored[0])
    assert receipt["provider_request_id"] == "gen-retained-bill"
    assert receipt["is_byok"] == (fault == "byok")
    assert receipt["charge"] == (None if fault == "unknown_charge" else "0.001")
    assert receipt["prompt_tokens"] == data["usage"]["prompt_tokens"]
    assert receipt["completion_tokens"] == data["usage"]["completion_tokens"]
    summary = deps.provider_usage.get_summary(
        tenant_id=run["client_id"], workflow_id=run["id"]
    )
    if fault != "unknown_charge":
        assert Decimal(summary["observed_charge"]) == Decimal("0.001")
    else:
        assert summary["observed_charge"] is None
        assert summary["included_unreported_request_count"] == 1
    assert summary["total_request_count"] == 1
    assert not conn.execute("SELECT 1 FROM provider_response_checkpoints").fetchone()
    assert (
        conn.execute("SELECT status FROM approval_effect_executions").fetchone()[0]
        == "uncertain"
    )
    assert not operation(client, run, action, "checkpoint").json()["available"]
    assert operation(client, run, action).status_code == 409 and calls == [1]


@pytest.mark.parametrize(
    "access", ["live", "session_expired", "approval_expired", "approval_revoked"]
)
def test_confirmed_abandonment_preserves_evidence_and_cannot_restart(
    pending, monkeypatch, access
):
    client, deps, connection, run, action, calls, state = pending
    conn = get_connection()
    if access == "session_expired":
        connection[1][0] += 121
    if access == "approval_expired":

        class Expired(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.now(timezone.utc) + timedelta(days=365)

        monkeypatch.setattr(
            "infrastructure.db.agent.checkpoint_scope.datetime", Expired
        )
    if access == "approval_revoked":
        conn.execute("UPDATE approval_records SET current_status='revoked'")
        conn.commit()
    evidence = {
        name: [tuple(r) for r in conn.execute(f"SELECT * FROM {name}")]
        for name in (
            "provider_usage_requests",
            "provider_usage_observations",
            "provider_response_checkpoints",
            "provider_checkpoint_waits",
            "approval_records",
        )
    }
    view = propose_cancel(client, run)
    assert view is not None
    confirmations = view["preflight"]["result"]["checkpoint_abandonments"]
    assert confirmations[0]["checkpoint_digest"] == state["checkpoint_digest"]
    assert any("Abandons the saved action" in item for item in view["consequences"])
    assert deps.agent_runs.get_agent_run(run_id=run["id"])["status"] == "paused"
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "executing"
    )
    response = confirm_cancel(client, run, view)
    assert response.status_code == 200, response.text
    assert response.json()["receipt"]["acknowledgement"] == "control_plane_canceled"
    assert deps.agent_runs.get_agent_run(run_id=run["id"])["status"] == "canceled"
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "failed"
    )
    effect = conn.execute(
        "SELECT status,error_code FROM approval_effect_executions"
    ).fetchone()
    assert tuple(effect) == ("uncertain", "checkpoint_abandoned")
    for name, rows in evidence.items():
        assert [tuple(r) for r in conn.execute(f"SELECT * FROM {name}")] == rows
    assert len(calls) == 1
    assert not conn.execute("SELECT 1 FROM provider_checkpoint_resumes").fetchone()
    assert not conn.execute("SELECT 1 FROM experiment_retrieval_snapshots").fetchone()
    replay = confirm_cancel(client, run, view)
    assert replay.status_code == 200 and replay.json()["receipt"]["replayed"]
    assert (
        replay.json()["receipt"]["receipt_digest"]
        == response.json()["receipt"]["receipt_digest"]
    )
    assert (
        operation(
            client,
            run,
            action,
            "continue",
            checkpoint_digest=state["checkpoint_digest"],
        ).status_code
        == 409
    )
    assert len(calls) == 1


@pytest.mark.parametrize(
    "change",
    [
        "lock",
        "response_corrupt",
        "partial_write",
        "uncertain",
        "unrelated_action",
        "consumed_wait",
    ],
)
@pytest.mark.parametrize("timing", ["before_proposal", "after_proposal"])
def test_abandonment_refuses_unproven_quiescence_and_stale_confirmation(
    pending, change, timing
):
    client, deps, connection, run, action, calls, state = pending
    view = propose_cancel(client, run) if timing == "after_proposal" else None
    conn = get_connection()
    if change == "lock":
        assert deps.agent_runs.acquire_run_lock(
            run_id=run["id"], lock_token="competing-worker"
        )
    elif change == "response_corrupt":
        conn.execute("DROP TRIGGER provider_response_checkpoints_no_update")
        conn.execute("UPDATE provider_response_checkpoints SET content='corrupt'")
    elif change == "partial_write":
        experiment = deps.experiments.get_experiment(
            run["experiment_id"], client_id=run["client_id"]
        )
        query = deps.query_batteries.list_queries(battery_id=experiment["battery_id"])[
            0
        ]
        deps.experiment_retrieval_snapshots.create_snapshot(
            experiment_id=experiment["id"],
            battery_id=experiment["battery_id"],
            query_id=query["id"],
            snapshot_version=1,
            retrieval={},
        )
    elif change == "uncertain":
        conn.execute("UPDATE approval_effect_executions SET status='uncertain'")
    elif change == "unrelated_action":
        other = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[1]
        conn.execute(
            "UPDATE agent_actions SET status='executing' WHERE id=?", (other["id"],)
        )
    else:
        # Simulate a consumed continuation whose process stopped before it ran.
        import hashlib

        conn.execute(
            "INSERT INTO provider_checkpoint_resumes VALUES (?,?,?,?,?)",
            (
                state["wait_id"],
                "{}",
                hashlib.sha256(b"{}").hexdigest(),
                run["principal_id"],
                datetime.now(timezone.utc).isoformat(),
            ),
        )
    conn.commit()
    if view:
        response = confirm_cancel(client, run, view)
        assert response.status_code == 409, response.text
    else:
        assert propose_cancel(client, run) is None
    assert not conn.execute("SELECT 1 FROM operator_cancel_receipts").fetchone()
    assert deps.agent_runs.get_agent_run(run_id=run["id"])["status"] == "paused"
    assert len(calls) == 1


def test_cancel_failure_rolls_back_abandonment_with_the_receipt(pending):
    client, deps, connection, run, action, calls, state = pending
    view = propose_cancel(client, run)
    conn = get_connection()
    before = {
        name: [tuple(r) for r in conn.execute(f"SELECT * FROM {name}")]
        for name in (
            "agent_runs",
            "agent_actions",
            "approval_effect_executions",
            "agent_events",
        )
    }
    conn.execute(
        "CREATE TRIGGER injected_cancel_failure BEFORE INSERT ON operator_cancel_receipts BEGIN SELECT RAISE(ABORT,'injected cancellation write failure'); END"
    )
    conn.commit()
    with pytest.raises(sqlite3.IntegrityError, match="injected cancellation"):
        confirm_cancel(client, run, view)
    for name, rows in before.items():
        assert [tuple(r) for r in conn.execute(f"SELECT * FROM {name}")] == rows
    assert len(calls) == 1
    conn.execute("DROP TRIGGER injected_cancel_failure")
    conn.commit()
    assert confirm_cancel(client, run, view).status_code == 200


def test_continuation_and_cancellation_cannot_both_own_the_wait(pending, monkeypatch):
    client, deps, connection, run, action, calls, state = pending
    view = propose_cancel(client, run)
    connection[2][0] = Decimal("0.001")
    entered, release = Event(), Event()
    inspect = deps.provider_accounting.read_budget_evidence

    def hold(**kwargs):
        entered.set()
        assert release.wait(10)
        return inspect(**kwargs)

    monkeypatch.setattr(deps.provider_accounting, "read_budget_evidence", hold)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(
            operation,
            client,
            run,
            action,
            "continue",
            checkpoint_digest=state["checkpoint_digest"],
        )
        try:
            assert entered.wait(10)
            rejected = confirm_cancel(client, run, view)
            assert rejected.status_code == 409, rejected.text
        finally:
            release.set()
        assert future.result(timeout=10).status_code == 200
    assert len(calls) == 2
    assert (
        not get_connection()
        .execute("SELECT 1 FROM operator_cancel_receipts")
        .fetchone()
    )
    assert (
        get_connection()
        .execute("SELECT status FROM approval_effect_executions")
        .fetchone()[0]
        == "succeeded"
    )


@pytest.mark.parametrize("pending", ["repeated_delay"], indirect=True)
def test_abandonment_binds_the_latest_paid_frontier_after_an_earlier_resume(pending):
    client, deps, connection, run, action, calls, state = pending
    connection[2][0] = Decimal("0.001")
    result = operation(
        client, run, action, "continue", checkpoint_digest=state["checkpoint_digest"]
    )
    assert result.status_code == 200 and result.json()["status"] == "paused"
    view = propose_cancel(client, run)
    checkpoint = view["preflight"]["result"]["checkpoint_abandonments"][0]
    assert checkpoint["saved_responses"] == 2
    assert checkpoint["checkpoint_digest"] != state["checkpoint_digest"]
    assert confirm_cancel(client, run, view).status_code == 200
    assert len(calls) == 2
    conn = get_connection()
    assert (
        conn.execute("SELECT count(*) FROM provider_usage_observations").fetchone()[0]
        == 2
    )
    assert (
        conn.execute("SELECT count(*) FROM provider_response_checkpoints").fetchone()[0]
        == 2
    )
    assert (
        conn.execute("SELECT count(*) FROM provider_checkpoint_resumes").fetchone()[0]
        == 1
    )

"""Real research and runtime, synthetic transport: paid calls cannot replay."""

from decimal import Decimal
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
from threading import Event
from types import SimpleNamespace

import pytest

from infrastructure.db.core.connection import get_connection
from tests.modules.test_operator_workspace import workspace_api as workspace_api
from tests.modules.test_phase2_pilot_recovery import approve_first
from tests.modules.test_provider_budget_evidence import paid
from tests.modules.test_session_provider_connections import (
    KEY,
    OWNER,
    _new_session_run,
    session_api as session_api,
    signed,
    store as store,
)


def operation(client, run, action, op="step", *, owner=OWNER, **extra):
    body, headers = signed(
        {"operation": op, "run_id": run["id"], "action_id": action["id"], **extra},
        owner=owner,
    )
    return client.post("/provider-sessions", content=body, headers=headers)


@pytest.fixture
def pending(session_api, monkeypatch, request):
    client, deps, connection, run, _ = _new_session_run(
        session_api,
        retention=getattr(request, "param", None)
        if getattr(request, "param", None) == "until_expiry"
        else "page_session",
    )
    repeated_delay = getattr(request, "param", None) == "repeated_delay"
    if repeated_delay:
        experiment = deps.experiments.get_experiment(
            run["experiment_id"], client_id=run["client_id"]
        )
        deps.query_batteries.add_query(
            battery_id=experiment["battery_id"],
            query_text="An independently evaluated shopping query",
        )
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    approve_first(client, run, action)
    calls = []

    def post(url, **kw):
        calls.append(kw["json"])
        # The first bill is returned in the response before the cumulative key
        # counter updates. All later bills update the counter immediately.
        if len(calls) > 1 and not repeated_delay:
            connection[2][0] += Decimal("0.001")
        content = (
            json.dumps(
                {
                    "products": [
                        {
                            "name": "Running shoe",
                            "source_url": "https://example.com/shoe",
                            "summary": "Training shoe",
                        }
                    ]
                }
            )
            if len(calls) % 2 == 1
            else "0.8"
        )
        data = paid(charge="0.001", identity=f"gen-checkpoint-{len(calls)}")
        data["choices"][0]["message"]["content"] = content
        return SimpleNamespace(status_code=200, json=lambda **_: data)

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", post)
    monkeypatch.setattr("shared.llm.openrouter_accounting.COUNTER_RECHECK_DELAYS", ())
    response = operation(client, run, action)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "paused"
    state = operation(client, run, action, "checkpoint")
    assert state.status_code == 200, state.text
    assert state.json()["available"] is True and state.json()["saved_responses"] == 1
    return client, deps, connection, run, action, calls, state.json()


def test_continue_reuses_paid_response_and_finishes_same_effect(pending):
    client, deps, connection, run, action, calls, state = pending
    conn = get_connection()
    original = dict(conn.execute("SELECT * FROM provider_usage_requests").fetchone())
    effect = conn.execute(
        "SELECT execution_id FROM approval_effect_executions"
    ).fetchone()[0]
    assert len(calls) == 1
    assert not conn.execute("SELECT 1 FROM experiment_retrieval_snapshots").fetchone()
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "executing"
    )
    assert operation(client, run, action).status_code == 409
    # While billing still lags, continuation is observation-only and leaves the
    # checkpoint usable. No action or transport is repeated.
    denied = operation(
        client, run, action, "continue", checkpoint_digest=state["checkpoint_digest"]
    )
    assert denied.status_code == 409 and len(calls) == 1
    assert deps.agent_runs.get_agent_run(run_id=run["id"])["status"] == "paused"
    connection[2][0] = Decimal("0.001")
    # Reload SQLite state; the earlier response is not a process-local cache.
    database = conn.execute("PRAGMA database_list").fetchone()[2]
    deps.set_database_path(database)
    result = operation(
        client, run, action, "continue", checkpoint_digest=state["checkpoint_digest"]
    )
    assert result.status_code == 200, result.text
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "executed"
    )
    conn = get_connection()
    assert len(calls) == 2 and calls[0] != calls[1]
    assert (
        conn.execute("SELECT count(*) FROM approval_effect_executions").fetchone()[0]
        == 1
    )
    assert (
        conn.execute(
            "SELECT status FROM approval_effect_executions WHERE execution_id=?",
            (effect,),
        ).fetchone()[0]
        == "succeeded"
    )
    assert (
        dict(
            conn.execute(
                "SELECT * FROM provider_usage_requests WHERE call_id=?",
                (original["call_id"],),
            ).fetchone()
        )
        == original
    )
    assert (
        conn.execute("SELECT count(*) FROM provider_usage_requests").fetchone()[0] == 2
    )
    assert (
        conn.execute("SELECT count(*) FROM provider_response_checkpoints").fetchone()[0]
        == 2
    )
    assert (
        conn.execute("SELECT count(*) FROM experiment_retrieval_snapshots").fetchone()[
            0
        ]
        == 1
    )
    assert (
        conn.execute("SELECT count(*) FROM provider_checkpoint_resumes").fetchone()[0]
        == 1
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
    assert len(calls) == 2
    assert KEY not in " ".join(
        str(tuple(r)) for r in conn.execute("SELECT * FROM provider_checkpoint_scopes")
    )


@pytest.mark.parametrize(
    "change",
    [
        "digest",
        "action",
        "principal",
        "membership",
        "queries",
        "experiment",
        "revoked",
        "expiry",
        "revision",
        "cancel",
        "session",
        "counter_ahead",
        "unknown_charge",
        "response_missing",
        "response_corrupt",
    ],
)
def test_changed_or_incomplete_recovery_never_dispatches(pending, change, monkeypatch):
    client, deps, connection, run, action, calls, state = pending
    conn = get_connection()
    digest = state["checkpoint_digest"]
    connection[2][0] = Decimal("0.001")
    if change == "digest":
        digest = "0" * 64
    if change == "action":
        action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[1]
    if change == "principal":
        conn.execute(
            "UPDATE principals SET status='revoked' WHERE id=?", (run["principal_id"],)
        )
    if change == "membership":
        conn.execute(
            "DELETE FROM client_users WHERE user_id=?",
            (run["principal_id"].removeprefix("human:"),),
        )
    if change == "queries":
        conn.execute(
            "UPDATE query_battery_queries SET query_text='Different buyer constraint'"
        )
    if change == "experiment":
        conn.execute("UPDATE experiments SET name='Changed experiment'")
    if change == "revoked":
        conn.execute(
            "DROP TRIGGER IF EXISTS approval_records_history_matches_projection"
        )
        conn.execute("UPDATE approval_records SET current_status='revoked'")
    if change == "expiry":

        class ExpiredClock(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.now(timezone.utc) + timedelta(days=365)

        monkeypatch.setattr(
            "infrastructure.db.agent.checkpoint_scope.datetime", ExpiredClock
        )
    if change == "revision":
        conn.execute(
            "UPDATE agent_runs SET active_graph_revision=active_graph_revision+1"
        )
    if change == "cancel":
        deps.agent_runs.update_agent_run(run_id=run["id"], status="canceled")
    if change == "session":
        connection[1][0] += 121
    if change == "counter_ahead":
        connection[2][0] = Decimal("0.002")
    if change in {"unknown_charge", "response_missing", "response_corrupt"}:
        # Simulated offline corruption, beyond normal append-only SQL writers.
        if change == "unknown_charge":
            conn.execute("DROP TRIGGER provider_usage_observation_no_update")
            conn.execute(
                "UPDATE provider_usage_observations SET observation_hash=?", ("0" * 64,)
            )
        elif change == "response_missing":
            conn.execute("DROP TRIGGER provider_response_checkpoints_no_delete")
            conn.execute("DELETE FROM provider_response_checkpoints")
        else:
            conn.execute("DROP TRIGGER provider_response_checkpoints_no_update")
            conn.execute(
                "UPDATE provider_response_checkpoints SET content='Forged content'"
            )
    conn.commit()
    response = operation(client, run, action, "continue", checkpoint_digest=digest)
    assert response.status_code in (401, 403, 409), response.text
    assert len(calls) == 1
    assert (
        get_connection()
        .execute("SELECT count(*) FROM provider_checkpoint_resumes")
        .fetchone()[0]
        == 0
    )
    assert (
        get_connection()
        .execute("SELECT count(*) FROM provider_usage_requests")
        .fetchone()[0]
        == 1
    )


@pytest.mark.parametrize("pending", ["repeated_delay"], indirect=True)
def test_repeated_waits_replay_each_exact_request_once_across_two_queries(pending):
    client, deps, connection, run, action, calls, state = pending
    initial_digest = state["checkpoint_digest"]
    for paid_count in range(1, 3):
        connection[2][0] = Decimal("0.001") * paid_count
        response = operation(
            client,
            run,
            action,
            "continue",
            checkpoint_digest=state["checkpoint_digest"],
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "paused"
        assert len(calls) == paid_count + 1
        state = operation(client, run, action, "checkpoint").json()
        assert state["available"] and state["saved_responses"] == paid_count + 1
        assert state["checkpoint_digest"] != initial_digest
    connection[2][0] = Decimal("0.003")
    result = operation(
        client, run, action, "continue", checkpoint_digest=state["checkpoint_digest"]
    )
    assert result.status_code == 200, result.text
    conn = get_connection()
    assert len(calls) == 4
    assert (
        conn.execute("SELECT count(*) FROM experiment_retrieval_snapshots").fetchone()[
            0
        ]
        == 2
    )
    assert (
        conn.execute("SELECT count(*) FROM provider_checkpoint_resumes").fetchone()[0]
        == 3
    )
    assert (
        conn.execute(
            "SELECT count(*) FROM approval_effect_executions WHERE status='succeeded'"
        ).fetchone()[0]
        == 1
    )


@pytest.mark.parametrize(
    "fault", ["query_changed", "approval_revoked", "lease_lost", "snapshot_write"]
)
def test_final_commit_rechecks_authority_and_rolls_back_partial_evidence(
    pending, monkeypatch, fault
):
    client, deps, connection, run, action, calls, state = pending
    connection[2][0] = Decimal("0.001")
    commit = deps.experiment_retrieval_snapshots.commit_protocol

    def inject(**kwargs):
        conn = get_connection()
        if fault == "query_changed":
            conn.execute(
                "UPDATE query_battery_queries SET query_text='Changed just before commit'"
            )
        elif fault == "approval_revoked":
            conn.execute("UPDATE approval_records SET current_status='revoked'")
        elif fault == "lease_lost":
            conn.execute(
                "UPDATE agent_runs SET lock_token='replacement',lock_expires_at=datetime('now','+1 minute')"
            )
        else:
            conn.execute(
                "CREATE TRIGGER inject_freeze_failure BEFORE UPDATE OF protocol_snapshot_version ON experiments BEGIN SELECT RAISE(ABORT,'injected after snapshot insertion'); END"
            )
        conn.commit()
        return commit(**kwargs)

    monkeypatch.setattr(deps.experiment_retrieval_snapshots, "commit_protocol", inject)
    response = operation(
        client, run, action, "continue", checkpoint_digest=state["checkpoint_digest"]
    )
    assert response.status_code == 409, response.text
    conn = get_connection()
    assert len(calls) == 2
    assert not conn.execute("SELECT 1 FROM experiment_retrieval_snapshots").fetchone()
    assert (
        conn.execute("SELECT protocol_snapshot_version FROM experiments").fetchone()[0]
        == 0
    )
    assert (
        conn.execute("SELECT count(*) FROM provider_response_checkpoints").fetchone()[0]
        == 2
    )
    assert (
        conn.execute("SELECT status FROM approval_effect_executions").fetchone()[0]
        == "uncertain"
    )
    assert not operation(client, run, action, "checkpoint").json().get("available")


def test_a_competing_owner_or_generic_resume_cannot_consume_checkpoint(pending):
    client, deps, connection, run, action, calls, state = pending
    connection[2][0] = Decimal("0.001")
    from api.runtime_composition import default_runtime
    from application.services.agent_runtime.runtime import AgentRuntimeError

    with pytest.raises(AgentRuntimeError, match="exact saved action"):
        default_runtime(deps).start_run(run_id=run["id"])
    conn = get_connection()
    with pytest.raises(sqlite3.IntegrityError, match="exact checkpoint"):
        conn.execute("UPDATE agent_runs SET status='running' WHERE id=?", (run["id"],))
    conn.rollback()
    assert deps.agent_runs.acquire_run_lock(run_id=run["id"], lock_token="competitor")
    denied = operation(
        client, run, action, "continue", checkpoint_digest=state["checkpoint_digest"]
    )
    assert denied.status_code == 409 and len(calls) == 1
    deps.agent_runs.release_run_lock(run_id=run["id"], lock_token="competitor")
    assert operation(client, run, action, "checkpoint").json()["available"]


@pytest.mark.parametrize("pending", ["page_session", "until_expiry"], indirect=True)
def test_concurrent_confirmations_have_one_continuation_owner(pending, monkeypatch):
    client, deps, connection, run, action, calls, state = pending
    connection[2][0] = Decimal("0.001")
    entered, release = Event(), Event()
    inspect = deps.provider_accounting.read_budget_evidence

    def hold_budget_read(**kwargs):
        entered.set()
        assert release.wait(10)
        return inspect(**kwargs)

    monkeypatch.setattr(
        deps.provider_accounting, "read_budget_evidence", hold_budget_read
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(
            operation,
            client,
            run,
            action,
            "continue",
            checkpoint_digest=state["checkpoint_digest"],
        )
        try:
            assert entered.wait(10)
            second = operation(
                client,
                run,
                action,
                "continue",
                checkpoint_digest=state["checkpoint_digest"],
                owner=(*OWNER[:2], "second-verified-login")
                if connection[0].state(owner=OWNER)["retention"] == "until_expiry"
                else OWNER,
            )
            assert second.status_code == 409 and len(calls) == 1
        finally:
            release.set()
        result = first.result(timeout=10)
    assert result.status_code == 200, result.text
    assert len(calls) == 2
    assert (
        get_connection()
        .execute("SELECT count(*) FROM provider_checkpoint_resumes")
        .fetchone()[0]
        == 1
    )


def test_changed_request_payload_cannot_reuse_or_repeat_a_paid_prefix(
    pending, monkeypatch
):
    client, deps, connection, run, action, calls, state = pending
    connection[2][0] = Decimal("0.001")
    from shared.llm.clients.openrouter import OpenRouterLLMClient

    request = OpenRouterLLMClient._request

    def changed_configuration(self, messages):
        self.config.temperature = 0.987
        return request(self, messages)

    monkeypatch.setattr(OpenRouterLLMClient, "_request", changed_configuration)
    result = operation(
        client, run, action, "continue", checkpoint_digest=state["checkpoint_digest"]
    )
    assert result.status_code == 409 and len(calls) == 1
    assert (
        not get_connection()
        .execute("SELECT 1 FROM experiment_retrieval_snapshots")
        .fetchone()
    )


def test_failure_to_save_wait_does_not_advertise_recoverability(
    session_api, monkeypatch
):
    def unavailable(**kwargs):
        raise sqlite3.OperationalError("Injected checkpoint persistence failure")

    monkeypatch.setattr(
        "infrastructure.db.agent.provider_usage.pause_checkpoint", unavailable
    )
    client, deps, connection, run, _ = _new_session_run(session_api)
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    approve_first(client, run, action)
    calls = []

    def post(*args, **kwargs):
        calls.append(kwargs)
        data = paid(charge="0.001", identity="gen-wait-write-fault")
        data["choices"][0]["message"]["content"] = (
            '{"products":[{"name":"Shoe","summary":"Training shoe","source_url":"https://example.com/shoe"}]}'
        )
        return SimpleNamespace(status_code=200, json=lambda **_: data)

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", post)
    monkeypatch.setattr("shared.llm.openrouter_accounting.COUNTER_RECHECK_DELAYS", ())
    response = operation(client, run, action)
    assert response.status_code == 409
    conn = get_connection()
    assert len(calls) == 1
    assert (
        conn.execute("SELECT count(*) FROM provider_response_checkpoints").fetchone()[0]
        == 1
    )
    assert not conn.execute("SELECT 1 FROM provider_checkpoint_waits").fetchone()
    assert deps.agent_runs.get_agent_run(run_id=run["id"])["status"] == "failed"
    assert (
        conn.execute("SELECT status FROM approval_effect_executions").fetchone()[0]
        == "uncertain"
    )


@pytest.mark.parametrize(
    "content",
    [{"unsupported": "object"}, "x" * 131073, "\ud800"],
    ids=["nontext", "oversize", "invalid_unicode"],
)
def test_uncacheable_response_keeps_its_charge_without_becoming_replayable(
    session_api, monkeypatch, content
):
    client, deps, connection, run, _ = _new_session_run(session_api)
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    approve_first(client, run, action)
    calls = []

    def post(*args, **kwargs):
        calls.append(kwargs)
        data = paid(charge="0.001", identity="gen-uncacheable-response")
        data["choices"][0]["message"]["content"] = content
        return SimpleNamespace(status_code=200, json=lambda **_: data)

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", post)
    response = operation(client, run, action)
    assert response.status_code == 409 and len(calls) == 1
    usage = deps.provider_usage.get_summary(
        tenant_id=run["client_id"], workflow_id=run["id"]
    )
    assert Decimal(usage["observed_charge"]) == Decimal("0.001")
    assert (
        not get_connection()
        .execute("SELECT 1 FROM provider_response_checkpoints")
        .fetchone()
    )
    assert not operation(client, run, action, "checkpoint").json()["available"]
    connection[2][0] = Decimal("0.001")
    assert operation(client, run, action).status_code == 409 and len(calls) == 1

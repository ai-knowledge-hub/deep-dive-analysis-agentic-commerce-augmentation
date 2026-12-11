"""Elapsed human authority is a wait; it never licenses repeated recorded work."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import sqlite3
from pathlib import Path
import json

import pytest

from application.services.agent_runtime.approval_ledger import (
    issue_action_approval_command,
)
from application.services.agent_runtime.runtime import AgentRuntimeService
from infrastructure.db.core.connection import get_connection
from tests.modules.approval_effect_support import approval_authority
from tests.modules.test_approval_effect_authorization import _run_and_action, _approve
from tests.modules.test_provider_connection_renewal import (
    between_actions as between_actions,
    prepare as prepare_connection,
    confirm as confirm_connection,
)
from tests.modules.test_session_provider_connections import (
    session_api as session_api,
    store as store,
    workspace_api as workspace_api,
    OWNER,
    signed,
)
from tests.modules.test_provider_checkpoint_recovery import operation
from tests.modules.test_operator_action_review import propose, confirm


@pytest.mark.parametrize("phase", ["admission", "pre_effect"])
def test_elapsed_approval_pauses_without_starting_effect(tmp_path, monkeypatch, phase):
    deps, run, action, _ = _run_and_action(tmp_path)
    started = datetime.now(timezone.utc) - timedelta(hours=1)
    if phase == "pre_effect":
        started = datetime.now(timezone.utc)
    approved = _approve(deps, run, action, occurred_at=started)
    if phase == "pre_effect":
        # Admission is valid, then time passes before the independently checked effect commit.
        from application.services.agent_runtime.runtime import authorized_execution

        original = authorized_execution.commit_pre_effect_authorization
        monkeypatch.setattr(
            authorized_execution,
            "commit_pre_effect_authorization",
            lambda **kw: original(**kw, now=started + timedelta(hours=1)),
        )
        from application.services.agent_runtime import approval_requests
        import infrastructure.db.agent.approval_renewals as approval_renewals

        class Later(datetime):
            @classmethod
            def now(cls, tz=None):
                return started + timedelta(hours=1)

        monkeypatch.setattr(approval_requests, "datetime", Later)
        monkeypatch.setattr(approval_renewals, "datetime", Later)
    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability",
        lambda **_: pytest.fail("expired authority reached execution"),
    )
    result = AgentRuntimeService(deps=deps).step_once(
        run_id=run["id"], user_id="operator-a"
    )
    assert result.run["status"] == "paused"
    assert result.action["status"] == "proposed"
    assert result.action["approval_id"] != approved["approval"]["approval_id"]
    c = get_connection()
    assert (
        c.execute("SELECT count(*) FROM approval_effect_executions").fetchone()[0] == 0
    )
    assert c.execute("SELECT count(*) FROM provider_usage_requests").fetchone()[0] == 0
    assert [
        r[0]
        for r in c.execute("SELECT current_status FROM approval_records ORDER BY rowid")
    ] == ["expired", "requested"]
    assert deps.agent_runs.get_agent_run(run_id=run["id"])["lock_token"] is None
    assert (
        c.execute(
            "SELECT count(*) FROM agent_events WHERE event_type='approval_waiting'"
        ).fetchone()[0]
        == 1
    )


def _approve_elapsed(deps, run, action):
    return issue_action_approval_command(
        deps=deps,
        run=run,
        action=action,
        command_type="approve",
        approving_authority=approval_authority(),
        idempotency_key="elapsed-approval",
        occurred_at=datetime.now(timezone.utc) - timedelta(hours=1),
    )


def test_expired_but_changed_scope_is_blocked_without_leaving_execution_stuck(tmp_path):
    deps, run, action, _ = _run_and_action(tmp_path)
    _approve_elapsed(deps, run, action)
    c = get_connection()
    c.execute(
        "UPDATE agent_actions SET inputs_json=json_set(inputs_json,'$.experiment_id','different') WHERE id=?",
        (action["id"],),
    )
    c.commit()
    from application.services.agent_runtime.runtime import AgentRuntimeError

    with pytest.raises(AgentRuntimeError):
        AgentRuntimeService(deps=deps).step_once(run_id=run["id"], user_id="operator-a")
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "failed"
    )
    assert deps.agent_runs.get_agent_run(run_id=run["id"])["lock_token"] is None
    assert (
        c.execute(
            "SELECT count(*) FROM approval_records WHERE current_status='requested'"
        ).fetchone()[0]
        == 0
    )


@pytest.mark.parametrize(
    "fault",
    [
        "approval_event",
        "request_record",
        "request_audit",
        "waiting_audit",
        "wait_audits_unavailable",
        "begin_transaction",
    ],
)
def test_automatic_expiry_write_failure_parks_claim_then_allows_governed_refresh(
    saved, fault, monkeypatch
):
    client, deps, _, run, action, calls, _ = saved
    c = get_connection()
    before = _preserved()
    approvals = [
        tuple(r) for r in c.execute("SELECT * FROM approval_records ORDER BY rowid")
    ]
    prefix = dict(
        c.execute(
            "SELECT * FROM agent_actions WHERE agent_run_id=? AND sequence=1",
            (run["id"],),
        ).fetchone()
    )
    fault_points = {
        "approval_event": ("approval_events", "1"),
        "request_record": ("approval_records", "NEW.current_status='requested'"),
        "request_audit": ("agent_events", "NEW.event_type='approval_requested'"),
        "waiting_audit": ("agent_events", "NEW.event_type='approval_waiting'"),
        "wait_audits_unavailable": (
            "agent_events",
            "NEW.event_type NOT IN ('action_executing','completion_decision_recorded')",
        ),
    }
    if fault == "begin_transaction":
        import infrastructure.db.agent.approval_renewals as approval_renewals

        transaction = approval_renewals.JoinedTransaction

        def unavailable_once(conn, savepoint):
            monkeypatch.setattr(approval_renewals, "JoinedTransaction", transaction)
            raise sqlite3.OperationalError("injected approval wait transaction failure")

        monkeypatch.setattr(approval_renewals, "JoinedTransaction", unavailable_once)
    else:
        table, when = fault_points[fault]
        c.execute(
            f"CREATE TRIGGER reject_expiry_write BEFORE INSERT ON {table} WHEN {when} BEGIN SELECT RAISE(ABORT,'injected expiry persistence fault'); END"
        )
    c.commit()
    call_count = len(calls)
    result = operation(client, run, action, "step")
    assert result.status_code == 200, result.text
    assert deps.agent_runs.get_agent_run(run_id=run["id"])["status"] == "paused"
    current = deps.agent_actions.get_agent_action(action_id=action["id"])
    assert current["status"] == "approved"
    assert "saving the fresh request failed" in current["error"]
    assert deps.agent_runs.get_agent_run(run_id=run["id"])["lock_token"] is None
    assert [
        tuple(r) for r in c.execute("SELECT * FROM approval_records ORDER BY rowid")
    ] == approvals
    assert _preserved() == before and len(calls) == call_count
    assert (
        dict(
            c.execute(
                "SELECT * FROM agent_actions WHERE id=?", (prefix["id"],)
            ).fetchone()
        )
        == prefix
    )
    state = operation(client, run, action, "approval_renewal_state")
    assert state.status_code == 200 and state.json()["available"] is True
    c.execute("DROP TRIGGER IF EXISTS reject_expiry_write")
    c.commit()
    refreshed = _confirm(saved, _prepare(saved))
    assert refreshed.status_code == 200, refreshed.text
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "proposed"
    )
    assert _preserved() == before and len(calls) == call_count


@pytest.mark.parametrize(
    "change", ["replacement_owner", "canceled", "recorded_outcome"]
)
def test_expiry_rollback_cannot_restore_a_claim_after_authority_or_effect_changes(
    saved, monkeypatch, change
):
    client, deps, _, run, action, calls, _ = saved
    import infrastructure.db.agent.approval_renewals as approval_renewals

    restore = approval_renewals.restore_unstarted_claim
    c = get_connection()
    c.execute(
        "CREATE TRIGGER reject_wait_audit BEFORE INSERT ON agent_events WHEN NEW.event_type='approval_waiting' BEGIN SELECT RAISE(ABORT,'injected expiry persistence fault'); END"
    )
    c.commit()

    def interleaved(conn, **kwargs):
        if change == "replacement_owner":
            conn.execute(
                "UPDATE agent_runs SET lock_token='replacement-owner' WHERE id=?",
                (run["id"],),
            )
        elif change == "canceled":
            conn.execute(
                "UPDATE agent_runs SET status='canceled' WHERE id=?", (run["id"],)
            )
        else:
            # Independently recorded output evidence must prevent a claim reset.
            conn.execute(
                "UPDATE agent_actions SET outputs_json=? WHERE id=?",
                (json.dumps({"saved": "effect outcome"}), action["id"]),
            )
        conn.commit()
        return restore(conn, **kwargs)

    monkeypatch.setattr(approval_renewals, "restore_unstarted_claim", interleaved)
    with pytest.raises(RuntimeError, match="Expiry claim"):
        operation(client, run, action, "step")
    current = deps.agent_runs.get_agent_run(run_id=run["id"])
    assert current["status"] == ("canceled" if change == "canceled" else "running")
    if change == "replacement_owner":
        assert current["lock_token"] == "replacement-owner"
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "executing"
    )
    assert len(calls) == 2


@pytest.fixture
def saved(between_actions):
    result = between_actions
    assert confirm_connection(result, prepare_connection(result)).status_code == 200
    client, deps, _, run, action, calls, _ = result
    _approve_elapsed(deps, run, action)
    return result


def _record_old_failure(result):
    """Reproduce the old runtime's actual crash projection, keeping real prefix receipts."""
    _, deps, _, run, action, _, _ = result
    from application.services.agent_runtime.approval_authorization import (
        ApprovalAuthorizationError,
    )
    from application.services.agent_runtime.runtime.authorized_execution import (
        AuthorizedExecutionState,
    )
    from application.services.agent_runtime.runtime.failures import (
        record_approval_authorization_failure,
    )

    # No lock_token selects the pre-fix failure path used by historical records.
    action = deps.agent_actions.get_agent_action(action_id=action["id"])
    deps.agent_actions.update_agent_action_status(
        action_id=action["id"], status="executing"
    )
    deps.agent_runs.update_agent_run(run_id=run["id"], status="running")
    record_approval_authorization_failure(
        deps=deps,
        run=run,
        action=action,
        state=AuthorizedExecutionState(),
        error=ApprovalAuthorizationError(
            "approval expired before effect execution",
            code="approval_expired",
            mismatches=("expires_at",),
        ),
    )


def _prepare(result):
    response = operation(result[0], result[3], result[4], "prepare_approval_renewal")
    assert response.status_code == 200, response.text
    return response.json()


def _confirm(result, proposal):
    return operation(
        result[0],
        result[3],
        result[4],
        "confirm_approval_renewal",
        proposal_id=proposal["proposal"]["proposal_id"],
        proposal_digest=proposal["proposal_digest"],
    )


def _preserved():
    c = get_connection()
    return {
        table: [tuple(r) for r in c.execute(f"SELECT * FROM {table} ORDER BY rowid")]
        for table in (
            "approval_effect_executions",
            "provider_usage_requests",
            "provider_usage_observations",
            "provider_response_checkpoints",
            "provider_budget_declarations",
            "provider_connection_grants",
        )
    }


def test_historical_expiry_confirm_preserves_paid_prefix_then_requires_fresh_approval(
    saved,
):
    client, deps, _, run, action, calls, _ = saved
    _record_old_failure(saved)
    before, call_count = _preserved(), len(calls)
    prefix = dict(
        get_connection()
        .execute(
            "SELECT * FROM agent_actions WHERE agent_run_id=? AND sequence=1",
            (run["id"],),
        )
        .fetchone()
    )
    proposal = _prepare(saved)
    assert deps.agent_runs.get_agent_run(run_id=run["id"])["status"] == "failed"
    result = _confirm(saved, proposal)
    assert result.status_code == 200, result.text
    assert result.json()["receipt"]["status"] == "awaiting_fresh_approval"
    assert _confirm(saved, proposal).json()["replayed"] is True
    assert _preserved() == before and len(calls) == call_count
    assert (
        dict(
            get_connection()
            .execute("SELECT * FROM agent_actions WHERE id=?", (prefix["id"],))
            .fetchone()
        )
        == prefix
    )
    assert deps.agent_runs.get_agent_run(run_id=run["id"])["status"] == "paused"
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "proposed"
    )
    # Read-only view, refresh, confirmation, or a duplicate cannot approve or spend.
    assert operation(client, run, action, "step").status_code == 409
    assert len(calls) == call_count
    approved = confirm(client, run, propose(client, run, action))
    assert approved.status_code == 200, approved.text
    assert len(calls) == call_count
    # Resume and execution remain separate from approval refresh.
    from tests.modules.test_operator_conversation_resume import (
        propose as propose_resume,
        confirm as confirm_resume,
    )

    resumed = confirm_resume(client, run, propose_resume(client, run))
    assert resumed.status_code == 200, resumed.text
    ran = operation(client, run, action, "step")
    assert ran.status_code == 200, ran.text
    assert len(calls) == call_count + 1
    assert (
        deps.agent_actions.get_agent_action(action_id=prefix["id"])["status"]
        == "executed"
    )


@pytest.mark.parametrize(
    "change",
    [
        "cancel",
        "active_lease",
        "input",
        "membership",
        "principal",
        "missing_denial",
        "denial_phase",
        "terminal_authority",
    ],
)
def test_changed_authority_or_ambiguous_work_cannot_be_reopened(saved, change):
    _record_old_failure(saved)
    proposal = _prepare(saved)
    c = get_connection()
    run, action = saved[3], saved[4]
    if change == "cancel":
        c.execute("UPDATE agent_runs SET status='canceled' WHERE id=?", (run["id"],))
    elif change == "active_lease":
        saved[1].agent_runs.acquire_run_lock(
            run_id=run["id"], lock_token="other", ttl_seconds=30
        )
    elif change == "input":
        c.execute(
            "UPDATE agent_actions SET inputs_json='{}' WHERE id=?", (action["id"],)
        )
    elif change == "membership":
        c.execute("UPDATE client_users SET role='analyst'")
    elif change == "principal":
        c.execute("UPDATE principals SET status='disabled' WHERE id=?", (OWNER[1],))
    elif change in {"missing_denial", "denial_phase"}:
        # An additional contradictory event cannot masquerade as the original expiry denial.
        saved[1].agent_events.create_agent_event(
            agent_run_id=run["id"],
            action_id=action["id"],
            sequence=2,
            event_type="approval_authorization_denied"
            if change == "denial_phase"
            else "action_failed",
            status="failed",
            anchors={
                "denial_code": "approval_expired",
                "authorization_phase": "effect",
                "approval_id": proposal["proposal"]["proof"]["expired_approval_id"],
            },
        )
    else:
        # Terminal projection alone is a blocker even if the old expiry event still exists.
        c.execute("UPDATE agent_runs SET state='completed' WHERE id=?", (run["id"],))
    c.commit()
    before = _preserved()
    response = _confirm(saved, proposal)
    assert response.status_code in {401, 403, 409}, response.text
    assert _preserved() == before
    assert (
        c.execute("SELECT count(*) FROM approval_renewal_receipts").fetchone()[0] == 0
    )


def test_competing_confirmations_create_one_request_and_replay(saved):
    _record_old_failure(saved)
    p1, p2 = _prepare(saved), _prepare(saved)
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda p: _confirm(saved, p), [p1, p2]))
    assert sorted(r.status_code for r in responses) == [200, 409]
    assert (
        get_connection()
        .execute(
            "SELECT count(*) FROM approval_records WHERE current_status='requested'"
        )
        .fetchone()[0]
        == 1
    )
    winner = p1 if responses[0].status_code == 200 else p2
    assert _confirm(saved, winner).json()["replayed"] is True


@pytest.mark.parametrize(
    "table", ["approval_events", "approval_renewal_receipts", "agent_events"]
)
def test_commit_failure_rolls_back_repair_and_new_request(saved, table):
    _record_old_failure(saved)
    proposal = _prepare(saved)
    c = get_connection()
    before = _preserved()
    old = [tuple(r) for r in c.execute("SELECT * FROM approval_records ORDER BY rowid")]
    c.execute(
        f"CREATE TRIGGER inject_fault BEFORE INSERT ON {table} BEGIN SELECT RAISE(ABORT,'injected commit failure'); END"
    )
    c.commit()
    try:
        response = _confirm(saved, proposal)
    except sqlite3.IntegrityError:
        pass
    else:
        assert response.status_code == 409
    assert (
        saved[1].agent_runs.get_agent_run(run_id=saved[3]["id"])["status"] == "failed"
    )
    assert [
        tuple(r) for r in c.execute("SELECT * FROM approval_records ORDER BY rowid")
    ] == old
    assert _preserved() == before


def test_returning_hours_later_refreshes_the_request_without_an_execution(
    saved, monkeypatch
):
    _record_old_failure(saved)
    first = _confirm(saved, _prepare(saved))
    assert first.status_code == 200, first.text
    original = _preserved()
    from application.services.agent_runtime import approval_requests, approval_renewal
    import infrastructure.db.agent.approval_renewals as approval_renewals

    future = datetime.now(timezone.utc) + timedelta(hours=3)

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return future

    for module in (approval_requests, approval_renewal, approval_renewals):
        monkeypatch.setattr(module, "datetime", Later)
    second = _confirm(saved, _prepare(saved))
    assert second.status_code == 200, second.text
    assert (
        second.json()["receipt"]["approval_id"]
        != first.json()["receipt"]["approval_id"]
    )
    assert _preserved() == original
    rows = (
        get_connection()
        .execute(
            "SELECT current_status FROM approval_records WHERE action_id=? ORDER BY rowid",
            (saved[4]["id"],),
        )
        .fetchall()
    )
    assert [r[0] for r in rows] == ["expired", "expired", "requested"]


def test_expired_refresh_proposal_can_be_reprepared_without_mutating_work(
    saved, monkeypatch
):
    _record_old_failure(saved)
    old = _prepare(saved)
    before = _preserved()
    import infrastructure.db.agent.approval_renewals as approval_renewals

    future = datetime.now(timezone.utc) + timedelta(minutes=11)

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return future

    monkeypatch.setattr(approval_renewals, "datetime", Later)
    assert _confirm(saved, old).status_code == 409
    assert _preserved() == before
    assert _confirm(saved, _prepare(saved)).status_code == 200


@pytest.mark.parametrize("effect_state", ["started", "uncertain"])
def test_committed_effect_cannot_be_relabelled_as_an_expiry_wait(
    between_actions, effect_state, monkeypatch
):
    client, deps, _, run, action, _, _ = between_actions
    assert (
        confirm_connection(
            between_actions, prepare_connection(between_actions)
        ).status_code
        == 200
    )
    from tests.modules.test_approval_effect_authorization import _commit_effect
    from application.services.agent_runtime.registry import get_capability_spec

    approved = _approve(deps, run, action)
    action = approved["action"]
    deps.agent_actions.update_agent_action_status(
        action_id=action["id"], status="executing"
    )
    effect = _commit_effect(
        deps, run, action, get_capability_spec(action["capability_name"])
    )
    if effect_state == "uncertain":
        from application.services.agent_runtime.approval_authorization import (
            mark_authorized_effect_uncertain,
        )

        mark_authorized_effect_uncertain(
            deps=deps,
            run=run,
            action=action,
            authorization=effect,
            error_code="interrupted",
        )
    deps.agent_runs.release_run_lock(run_id=run["id"], lock_token="worker-a")
    import infrastructure.db.agent.approval_renewals as approval_renewals

    future = datetime.now(timezone.utc) + timedelta(hours=2)

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return future

    monkeypatch.setattr(approval_renewals, "datetime", Later)
    _record_old_failure(between_actions)
    # Even an expiry-shaped denial cannot erase independently recorded work.
    response = operation(client, run, action, "prepare_approval_renewal")
    assert response.status_code == 409, response.text
    assert (
        deps.approval_ledger.get_effect_execution_for_action(
            tenant_id=OWNER[0], workflow_id=run["id"], action_id=action["id"]
        )["status"]
        == effect_state
    )


def test_migration_preserves_old_work_and_allows_only_one_live_request(saved):
    c = get_connection()
    c.execute("DROP INDEX idx_approval_records_one_live_per_action")
    c.execute(
        "CREATE UNIQUE INDEX idx_approval_records_one_lineage_per_action ON approval_records(tenant_id,workflow_id,action_id)"
    )
    before = _preserved()
    old = [tuple(r) for r in c.execute("SELECT * FROM approval_records ORDER BY rowid")]
    c.commit()
    script = Path("shared/db/migrations/071_approval_renewal.sql").read_text()
    c.executescript(script)
    assert _preserved() == before
    assert [
        tuple(r) for r in c.execute("SELECT * FROM approval_records ORDER BY rowid")
    ] == old
    _record_old_failure(saved)
    response = _confirm(saved, _prepare(saved))
    assert response.status_code == 200, response.text
    assert (
        c.execute(
            "SELECT count(*) FROM approval_records WHERE action_id=?", (saved[4]["id"],)
        ).fetchone()[0]
        == 2
    )
    with pytest.raises(sqlite3.IntegrityError):
        c.execute(
            "INSERT INTO approval_records SELECT 'duplicate-live',tenant_id,workflow_id,action_id,current_sequence,current_status,envelope_json,envelope_digest,created_at,updated_at FROM approval_records WHERE approval_id=?",
            (response.json()["receipt"]["approval_id"],),
        )
    c.rollback()
    c.executescript(script)
    assert _preserved() == before


@pytest.mark.parametrize(
    "table", ["approval_renewal_proposals", "approval_renewal_receipts"]
)
def test_refresh_decisions_are_immutable(saved, table):
    _record_old_failure(saved)
    proposal = _prepare(saved)
    assert _confirm(saved, proposal).status_code == 200
    c = get_connection()
    for command in (
        f"UPDATE {table} SET proposal_id=proposal_id",
        f"DELETE FROM {table}",
    ):
        with pytest.raises(sqlite3.IntegrityError):
            c.execute(command)
        c.rollback()


@pytest.mark.parametrize(
    "operation",
    ["approval_renewal_state", "prepare_approval_renewal", "confirm_approval_renewal"],
)
def test_refresh_operations_require_the_exact_authenticated_body(saved, operation):
    _record_old_failure(saved)
    proposal = _prepare(saved)
    body = {
        "operation": operation,
        "run_id": saved[3]["id"],
        "action_id": saved[4]["id"],
    }
    if operation == "confirm_approval_renewal":
        body.update(
            proposal_id=proposal["proposal"]["proposal_id"],
            proposal_digest=proposal["proposal_digest"],
        )
    before = _preserved()
    client = saved[0]
    assert client.post("/provider-sessions", json=body).status_code == 401
    _, headers = signed(body)
    tampered = {**body, "action_id": "different-action"}
    assert (
        client.post(
            "/provider-sessions", content=json.dumps(tampered), headers=headers
        ).status_code
        == 401
    )
    assert _preserved() == before
    assert (
        saved[1].agent_runs.get_agent_run(run_id=saved[3]["id"])["status"] == "failed"
    )


def _visit_other_tenant(saved):
    from tests.test_operator_conversation_api import _run, _headers

    client, deps = saved[:2]
    other = "other-authorized-tenant"
    deps.clients.create_client(client_id=other, name="Other authorized tenant")
    deps.clients.add_client_user(
        client_id=other, user_id=OWNER[1].removeprefix("human:"), role="owner"
    )
    other_run = _run(deps, tenant_id=other)
    visited = client.get(
        f"/conversation/operator/runs/{other_run['id']}/commands",
        params={"client_id": other},
        headers=_headers(client_id=other),
    )
    assert visited.status_code == 200, visited.text
    assert (
        get_connection()
        .execute("SELECT tenant_id FROM principals WHERE id=?", (OWNER[1],))
        .fetchone()[0]
        == other
    )
    return other


@pytest.mark.parametrize("visit", ["before_prepare", "after_prepare"])
def test_global_human_can_refresh_original_tenant_after_visiting_another(saved, visit):
    _record_old_failure(saved)
    proposal = _prepare(saved) if visit == "after_prepare" else None
    other = _visit_other_tenant(saved)
    client, deps, _, run, action, calls, _ = saved
    before = _preserved()
    body, headers = signed({"operation": "access", "run_id": run["id"]})
    access = client.post("/provider-sessions", content=body, headers=headers)
    assert access.status_code == 200, access.text
    state = operation(client, run, action, "approval_renewal_state")
    assert state.status_code == 200 and state.json()["available"] is True
    result = _confirm(saved, proposal or _prepare(saved))
    assert result.status_code == 200, result.text
    assert (
        get_connection()
        .execute("SELECT tenant_id FROM principals WHERE id=?", (OWNER[1],))
        .fetchone()[0]
        == other
    )
    assert _preserved() == before and len(calls) == 2
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "proposed"
    )


@pytest.mark.parametrize("membership", ["missing", "analyst"])
def test_other_tenant_membership_cannot_replace_authority_in_the_run_tenant(
    saved, membership
):
    _record_old_failure(saved)
    _visit_other_tenant(saved)
    client, deps, _, run, action, calls, _ = saved
    c = get_connection()
    if membership == "missing":
        c.execute("DELETE FROM client_users WHERE client_id=?", (OWNER[0],))
    else:
        c.execute(
            "UPDATE client_users SET role='analyst' WHERE client_id=?", (OWNER[0],)
        )
    c.commit()
    before = _preserved()
    state = deps.approval_ledger.approval_renewal_state(
        tenant_id=OWNER[0],
        workflow_id=run["id"],
        principal_id=OWNER[1],
        action_id=action["id"],
    )
    assert state["available"] is False
    assert operation(client, run, action, "prepare_approval_renewal").status_code == 403
    assert _preserved() == before and len(calls) == 2

"""Human review, real lease timing and restart after a committed host effect."""

import json
import time

import pytest

from api.runtime_composition import default_completion_coordinator, default_runtime
from application.services.agent_runtime.runtime import AgentRuntimeError
from application.services.agent_runtime.worker import AgentRuntimeWorkerService
from application.services.workflow_outcomes.contracts import OutcomeLedgerConflict
from infrastructure.db.core.connection import get_connection
from tests.modules.test_operator_workspace import (
    workspace_api as workspace_api,
    experiment,
    prepare,
    confirm as create_run,
)
from tests.modules.test_operator_action_review import propose, confirm
from tests.test_operator_conversation_api import TENANT


def supervised_run(workspace_api):
    client, deps = workspace_api
    experiment(deps)
    created = create_run(client, prepare(client).json())
    assert created.status_code == 200, created.text
    run = deps.agent_runs.get_agent_run(run_id=created.json()["run_id"])
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    return client, deps, run, action


def approve_first(client, run, action):
    response = confirm(client, run, propose(client, run, action))
    assert response.status_code == 200, response.text


def test_idle_polling_does_not_invalidate_review_but_live_lock_does(workspace_api):
    client, deps, run, action = supervised_run(workspace_api)
    worker = AgentRuntimeWorkerService(
        deps=deps, completion_coordinator=default_completion_coordinator(deps)
    )
    # Initial completion authority is a material change. Review only after its
    # first publication, then challenge later idle polls.
    worker.tick_client(client_id=TENANT, user_id="scheduler")
    proposal = propose(client, run, action)
    for _ in range(2):
        assert (
            worker.tick_client(client_id=TENANT, user_id="scheduler")[
                "steps_executed_total"
            ]
            == 0
        )
    conn = get_connection()
    conn.execute(
        "UPDATE agent_runs SET updated_at='2030-01-01', last_heartbeat_at='2030-01-01' WHERE id=?",
        (run["id"],),
    )
    conn.commit()
    assert deps.agent_runs.acquire_run_lock(run_id=run["id"], lock_token="competitor")
    assert confirm(client, run, proposal).status_code == 409
    deps.agent_runs.release_run_lock(run_id=run["id"], lock_token="competitor")
    response = confirm(client, run, proposal)
    assert response.status_code == 200, response.text
    assert (
        conn.execute("SELECT count(*) FROM approval_effect_executions").fetchone()[0]
        == 0
    )


@pytest.mark.parametrize("fault", ["after_evidence", "expired_lease"])
def test_restart_reconciles_committed_effect_without_repeating_it(
    workspace_api, monkeypatch, fault
):
    client, deps, run, action = supervised_run(workspace_api)
    approve_first(client, run, action)
    calls = []

    def provider(**_):
        calls.append(action["id"])
        return {"snapshot_version": 1, "status": "frozen"}

    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability", provider
    )
    coordinator = default_completion_coordinator(deps)
    validate = coordinator._service.validate_submitted_result

    def fail_after_evidence(**kwargs):
        if fault == "expired_lease":
            conn = get_connection()
            conn.execute(
                "UPDATE agent_runs SET lock_expires_at=datetime('now','-1 second') WHERE id=?",
                (run["id"],),
            )
            conn.commit()
            return validate(**kwargs)
        raise OutcomeLedgerConflict("injected after evidence persistence")

    monkeypatch.setattr(
        coordinator._service, "validate_submitted_result", fail_after_evidence
    )
    from application.services.agent_runtime.runtime import AgentRuntimeService

    runtime = AgentRuntimeService(deps=deps, completion_coordinator=coordinator)
    with pytest.raises(AgentRuntimeError, match="result reconciliation"):
        runtime.step_once(run_id=run["id"], user_id="scheduler")
    conn = get_connection()
    evidence_before = dict(
        conn.execute("SELECT * FROM workflow_evidence_records").fetchone()
    )
    effect_before = dict(
        conn.execute("SELECT * FROM approval_effect_executions").fetchone()
    )
    assert effect_before["status"] == "succeeded"
    assert conn.execute("SELECT count(*) FROM workflow_task_results").fetchone()[0] == 0
    if fault == "after_evidence":
        assert (
            "result reconciliation"
            in deps.agent_runs.get_agent_run(run_id=run["id"])["error"]
        )

    # Reopen storage and coordinator; any provider invocation now is a failure.
    database = conn.execute("PRAGMA database_list").fetchone()[2]
    deps.set_database_path(database)
    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability",
        lambda **_: pytest.fail("committed effect was repeated"),
    )
    worker = AgentRuntimeWorkerService(
        deps=deps, completion_coordinator=default_completion_coordinator(deps)
    )
    assert (
        worker.tick_client(client_id=TENANT, user_id="scheduler")[
            "steps_executed_total"
        ]
        == 0
    )
    conn = get_connection()
    assert (
        dict(conn.execute("SELECT * FROM workflow_evidence_records").fetchone())
        == evidence_before
    )
    assert (
        dict(conn.execute("SELECT * FROM approval_effect_executions").fetchone())
        == effect_before
    )
    results = conn.execute(
        "SELECT task_id,validation_status FROM workflow_task_results"
    ).fetchall()
    assert [(r["task_id"], r["validation_status"]) for r in results] == [
        (action["id"], "accepted")
    ]
    persisted = deps.agent_runs.get_agent_run(run_id=run["id"])
    assert persisted["state"] == "retrieval_snapshots_ready"
    assert persisted["completion_projection_is_current"] is True
    assert persisted["completion_projection"]["completion_status"] == "incomplete"
    assert persisted["error"] is None
    deps.workflow_compatibility.project_sequential_run(
        tenant_id=TENANT, run_id=run["id"]
    )
    assert len(calls) == 1
    assert all(
        a["status"] == "proposed"
        for a in deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[1:]
    )


@pytest.mark.parametrize("mutation", ["outputs", "tool", "capability", "status"])
def test_host_receipt_projection_rejects_substituted_action(
    workspace_api, monkeypatch, mutation
):
    client, deps, run, action = supervised_run(workspace_api)
    approve_first(client, run, action)
    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability",
        lambda **_: {"snapshot_version": 1},
    )
    default_runtime(deps).step_once(run_id=run["id"], user_id="scheduler")
    deps.workflow_compatibility.project_sequential_run(
        tenant_id=TENANT, run_id=run["id"]
    )
    column, value = {
        "outputs": ("outputs_json", json.dumps({"snapshot_version": 999})),
        "tool": ("tool_id", "another.valid.tool"),
        "capability": ("capability_name", "recommend_next_action"),
        "status": ("status", "proposed"),
    }[mutation]
    conn = get_connection()
    conn.execute(
        f"UPDATE agent_actions SET {column}=? WHERE id=?", (value, action["id"])
    )
    conn.commit()
    if mutation in {"tool", "capability"}:
        result = deps.workflow_compatibility.project_sequential_run(
            tenant_id=TENANT, run_id=run["id"]
        )
        assert result["outcome"] == "drifted"
        assert result["error_code"] == "structural_drift"
    else:
        with pytest.raises(ValueError, match="host receipt provenance"):
            deps.workflow_compatibility.project_sequential_run(
                tenant_id=TENANT, run_id=run["id"]
            )


def test_lease_renewal_outlives_ttl_and_never_revives_expired_or_stolen_lease(
    workspace_api,
):
    _, deps, run, _ = supervised_run(workspace_api)
    assert deps.agent_runs.acquire_run_lock(
        run_id=run["id"], lock_token="owner", ttl_seconds=2
    )
    with deps.agent_runs.maintain_run_lock(
        run_id=run["id"], lock_token="owner", ttl_seconds=2
    ) as owned:
        time.sleep(2.5)
        assert owned()
        assert not deps.agent_runs.acquire_run_lock(
            run_id=run["id"], lock_token="competitor", ttl_seconds=2
        )
    conn = get_connection()
    conn.execute(
        "UPDATE agent_runs SET lock_expires_at=datetime('now','-1 second') WHERE id=?",
        (run["id"],),
    )
    conn.commit()
    assert not deps.agent_runs.heartbeat_run_lock(run_id=run["id"], lock_token="owner")
    assert deps.agent_runs.acquire_run_lock(run_id=run["id"], lock_token="competitor")
    assert not deps.agent_runs.heartbeat_run_lock(run_id=run["id"], lock_token="owner")
    assert not deps.agent_runs.release_run_lock(run_id=run["id"], lock_token="owner")


def test_slow_capability_keeps_lease_until_its_result_is_accepted(
    workspace_api, monkeypatch
):
    from application.services.agent_runtime.runtime import AgentRuntimeService

    client, deps, run, action = supervised_run(workspace_api)
    approve_first(client, run, action)

    def slow_provider(**_):
        time.sleep(5.5)
        assert not deps.agent_runs.acquire_run_lock(
            run_id=run["id"], lock_token="competing-worker"
        )
        return {"snapshot_version": 1}

    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability", slow_provider
    )
    runtime = AgentRuntimeService(
        deps=deps,
        lock_ttl_seconds=5,
        completion_coordinator=default_completion_coordinator(deps),
    )
    result = runtime.step_once(run_id=run["id"], user_id="scheduler")
    assert result.action["status"] == "executed"
    assert result.run["completion_projection_is_current"] is True
    assert (
        get_connection()
        .execute(
            "SELECT count(*) FROM workflow_task_results WHERE validation_status='accepted'"
        )
        .fetchone()[0]
        == 1
    )


def test_lost_owner_preserves_receipt_but_cannot_accept_result(
    workspace_api, monkeypatch
):
    from application.services.agent_runtime.runtime import RunBusyError

    client, deps, run, action = supervised_run(workspace_api)
    approve_first(client, run, action)

    def provider(**_):
        conn = get_connection()
        conn.execute(
            "UPDATE agent_runs SET lock_token='new-owner', lock_expires_at=datetime('now','+30 seconds') WHERE id=?",
            (run["id"],),
        )
        conn.commit()
        return {"snapshot_version": 1}

    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability", provider
    )
    with pytest.raises(RunBusyError, match="lease was lost"):
        default_runtime(deps).step_once(run_id=run["id"], user_id="old-owner")
    conn = get_connection()
    assert (
        conn.execute("SELECT status FROM approval_effect_executions").fetchone()[0]
        == "succeeded"
    )
    assert conn.execute("SELECT count(*) FROM workflow_task_results").fetchone()[0] == 0
    assert deps.agent_runs.get_agent_run(run_id=run["id"])["lock_token"] == "new-owner"

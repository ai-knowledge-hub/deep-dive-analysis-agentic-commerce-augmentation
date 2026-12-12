"""A long pause must not require another effect to close completed receipts."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib

import pytest

from api.runtime_composition import default_completion_coordinator
from application.services.agent_runtime.runtime import AgentRuntimeService
from application.services.agent_runtime.runtime.payloads import hash_payload
from application.services.workflow_outcomes.contracts import (
    OutcomeLedgerCommand,
    OutcomeLedgerConflict,
)
from application.services.workflow_outcomes.production import (
    PRODUCTION_HOST_AUTHORITY,
    SequentialCompletionCoordinator,
)
from application.services.workflow_outcomes.service import WorkflowOutcomeService
from domain.workflow import (
    AuthoritativeTaskDefinition,
    CompletionCriteria,
    EvidenceRequirement,
)
from infrastructure.db.core.connection import get_connection
from infrastructure.db.workflow.outcome_ledger import SQLiteWorkflowOutcomeLedger
from tests.modules.test_approval_effect_authorization import (
    _run_and_action,
    _additional_action,
    _approve,
)


@pytest.fixture
def saved_run(tmp_path, monkeypatch):
    deps, run, first, spec = _run_and_action(
        tmp_path, capability_name="recommend_next_action"
    )
    second = _additional_action(deps, run, spec)
    now = datetime.now(timezone.utc)
    legacy_authority = replace(
        PRODUCTION_HOST_AUTHORITY,
        criteria_authority_hash=hashlib.sha256(
            b"sequential-completion-policy:v1"
        ).hexdigest(),
    )
    store = SQLiteWorkflowOutcomeLedger(host_authority=legacy_authority)
    legacy = SequentialCompletionCoordinator(deps=deps, store=store)
    legacy._service = WorkflowOutcomeService(
        store=store, host_authority=legacy_authority
    )
    actions = sorted([first, second], key=lambda a: a["id"])
    definitions = tuple(
        AuthoritativeTaskDefinition(
            task_id=a["id"],
            task_input_hash=hash_payload(a["inputs"]),
            result_schema_id="agent-action-output",
            result_schema_version="v1",
            result_schema_hash=hashlib.sha256(
                b"agent-action-output:v1:canonical-json-object"
            ).hexdigest(),
        )
        for a in actions
    )
    criteria = CompletionCriteria(
        criteria_id="legacy-action-completion",
        schema_version="1.0",
        tenant_id=run["client_id"],
        workflow_id=run["id"],
        graph_revision=1,
        objective_id=f"agent-run:{run['id']}",
        criteria_version="v1:fixture",
        publishing_authority=legacy_authority.publishing_authority,
        authority_hash=legacy_authority.criteria_authority_hash,
        required_task_ids=tuple(a["id"] for a in actions),
        evidence_requirements=tuple(
            EvidenceRequirement(
                requirement_id=f"action-output:{a['id']}",
                task_id=a["id"],
                min_items=1,
                max_age_seconds=86400,
                require_verified_receipt=False,
                allowed_source_types=("sequential_runtime",),
            )
            for a in actions
        ),
        created_at=now,
    )
    authority = legacy_authority.publishing_authority
    publication = legacy._service.publish_completion_contract(
        command=OutcomeLedgerCommand(
            command_id="legacy-publish",
            tenant_id=run["client_id"],
            workflow_id=run["id"],
            principal_id=authority.principal_id,
            authority_source=authority.authority_source,
            authority_version=authority.authority_version,
            idempotency_key="legacy-publish",
            issued_at=now,
        ),
        criteria=criteria,
        task_definitions=definitions,
    )
    calls = []
    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability",
        lambda **kw: (
            calls.append(kw)
            or {
                "status": "next_action_recommended",
                "recommendation": {"action": "iterate_variant"},
            }
        ),
    )
    for action in (first, second):
        _approve(deps, deps.agent_runs.get_agent_run(run_id=run["id"]), action)
        executed = AgentRuntimeService(deps=deps).step_once(
            run_id=run["id"], user_id="operator-a"
        )
        assert executed.action["status"] == "executed"
        token = f"accept:{action['id']}"
        assert deps.agent_runs.acquire_run_lock(run_id=run["id"], lock_token=token)
        try:
            observed = datetime.now(timezone.utc)
            store.register_sequential_attempt_authority(
                tenant_id=run["client_id"],
                workflow_id=run["id"],
                action_id=action["id"],
                created_at=observed.isoformat(),
            )
            legacy._accept_action_result(
                run=deps.agent_runs.get_agent_run(run_id=run["id"]),
                action=executed.action,
                criteria_id=criteria.criteria_id,
                criteria_hash=publication["artifact_digest"],
                lock_token=token,
                now=observed,
            )
        finally:
            deps.agent_runs.release_run_lock(run_id=run["id"], lock_token=token)
    later = datetime.now(timezone.utc) + timedelta(days=3)
    deps.agent_runs.update_agent_run(run_id=run["id"], status="running")
    token = "legacy-evaluation"
    assert deps.agent_runs.acquire_run_lock(run_id=run["id"], lock_token=token)
    try:
        legacy._evaluate(
            run=deps.agent_runs.get_agent_run(run_id=run["id"]),
            criteria_id=criteria.criteria_id,
            criteria_hash=publication["artifact_digest"],
            lock_token=token,
            now=later,
            projected_run_state="posterior_updated",
        )
    finally:
        deps.agent_runs.release_run_lock(run_id=run["id"], lock_token=token)

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return later + timedelta(minutes=1)

    monkeypatch.setattr(
        "application.services.workflow_outcomes.production.datetime", Later
    )
    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability",
        lambda **_: pytest.fail("closure repeated an effect"),
    )
    assert len(calls) == 2
    return deps, run, default_completion_coordinator(deps)


def _rows():
    conn = get_connection()
    return {
        r[0]: [
            tuple(x)
            for x in conn.execute('SELECT * FROM "' + r[0] + '" ORDER BY rowid')
        ]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    }


@pytest.mark.parametrize("stale_lease", [False, True])
def test_legacy_closure_preserves_receipts_and_old_decisions_and_replays(
    saved_run, stale_lease
):
    deps, run, coordinator = saved_run
    if stale_lease:
        get_connection().execute(
            "UPDATE agent_runs SET lock_token='crashed-worker',lock_expires_at=datetime('now','-1 hour') WHERE id=?",
            (run["id"],),
        )
        get_connection().commit()
    before = _rows()
    view = coordinator.get_completion_read_model(
        tenant_id=run["client_id"], workflow_id=run["id"]
    )
    old_id = view["authoritative_decision"]["decision_id"]
    assert len(view["authoritative_decision"]["blockers"]["stale_evidence_ids"]) == 2

    closed = coordinator.reconcile_completed_run(
        tenant_id=run["client_id"], workflow_id=run["id"]
    )

    assert closed["status"] == "completed" and closed["lock_token"] is None
    view = coordinator.get_completion_read_model(
        tenant_id=run["client_id"], workflow_id=run["id"]
    )
    assert view["projection"]["state"] == "current"
    assert view["authoritative_decision"]["status"] == "complete"
    after = _rows()
    for table in [
        "agent_actions",
        "approval_records",
        "approval_events",
        "approval_effect_executions",
        "workflow_task_results",
        "workflow_evidence_records",
        "provider_usage_requests",
    ]:
        assert after[table] == before[table], table
    assert (
        after["workflow_completion_decisions"][:-1]
        == before["workflow_completion_decisions"]
    )
    assert (
        coordinator._service.reproduce_decision(
            tenant_id=run["client_id"], workflow_id=run["id"], decision_id=old_id
        ).status.value
        == "incomplete"
    )
    coordinator.reconcile_completed_run(
        tenant_id=run["client_id"], workflow_id=run["id"]
    )
    assert _rows() == after


@pytest.mark.parametrize(
    "fault",
    [
        "tenant",
        "lease",
        "unknown_lease",
        "pending",
        "failed",
        "canceled",
        "planned",
        "paused",
        "output",
        "receipt",
        "result",
    ],
)
def test_closure_rejects_ineligible_or_inconsistent_work(saved_run, fault):
    deps, run, coordinator = saved_run
    conn = get_connection()
    tenant = run["client_id"]
    if fault == "tenant":
        tenant = "other-tenant"
    elif fault == "lease":
        deps.agent_runs.acquire_run_lock(run_id=run["id"], lock_token="active-worker")
    elif fault == "unknown_lease":
        conn.execute(
            "UPDATE agent_runs SET lock_token='unknown-owner', lock_expires_at=NULL WHERE id=?",
            (run["id"],),
        )
    elif fault in {"failed", "canceled", "planned", "paused"}:
        conn.execute("UPDATE agent_runs SET status=? WHERE id=?", (fault, run["id"]))
    elif fault == "pending":
        conn.execute("UPDATE agent_actions SET status='proposed' WHERE sequence=2")
    elif fault == "output":
        conn.execute("UPDATE agent_actions SET outputs_json='{}' WHERE sequence=1")
    elif fault == "receipt":
        conn.execute("UPDATE agent_actions SET receipt_id=NULL WHERE sequence=1")
    else:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("DROP TRIGGER workflow_task_results_no_delete")
        conn.execute("DELETE FROM workflow_task_results")
    conn.commit()
    before = _rows()
    with pytest.raises(OutcomeLedgerConflict):
        coordinator.reconcile_completed_run(tenant_id=tenant, workflow_id=run["id"])
    assert _rows() == before


def test_closure_rolls_back_policy_upgrade_and_lease_on_audit_fault(saved_run):
    _, run, coordinator = saved_run
    conn = get_connection()
    conn.executescript("""CREATE TRIGGER closure_audit_fault BEFORE INSERT ON agent_events
        WHEN NEW.event_type='completion_decision_recorded'
        BEGIN SELECT RAISE(ABORT,'closure audit unavailable'); END;""")
    before = _rows()
    with pytest.raises(OutcomeLedgerConflict):
        coordinator.reconcile_completed_run(
            tenant_id=run["client_id"], workflow_id=run["id"]
        )
    assert _rows() == before


def test_competing_closures_append_one_decision(saved_run):
    deps, run, _ = saved_run
    before = len(_rows()["workflow_completion_decisions"])

    def close(_):
        return default_completion_coordinator(deps).reconcile_completed_run(
            tenant_id=run["client_id"], workflow_id=run["id"]
        )["status"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(close, range(2))) == ["completed", "completed"]
    assert len(_rows()["workflow_completion_decisions"]) == before + 1


def test_final_commit_rechecks_receipts_after_early_validation(saved_run, monkeypatch):
    _, run, coordinator = saved_run
    original = coordinator._store.commit_completion_decision
    before = _rows()

    def lose_receipt(**kwargs):
        conn = get_connection()
        conn.execute("DROP TRIGGER approval_effect_snapshot_immutable")
        conn.execute("DROP TRIGGER approval_effect_executions_monotonic")
        conn.execute(
            "UPDATE approval_effect_executions SET authorization_snapshot_digest=?",
            ("f" * 64,),
        )
        return original(**kwargs)

    monkeypatch.setattr(coordinator._store, "commit_completion_decision", lose_receipt)
    with pytest.raises(OutcomeLedgerConflict):
        coordinator.reconcile_completed_run(
            tenant_id=run["client_id"], workflow_id=run["id"]
        )
    assert _rows() == before

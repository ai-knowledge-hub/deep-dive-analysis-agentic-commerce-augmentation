"""An applied 064 ledger upgrades without a live app connection or backfill."""

import hashlib
import shutil
import sqlite3

import pytest

import infrastructure.db.agent.provider_budget as provider_budget
from shared.db.connection import get_connection
from shared.db.migrations import MIGRATIONS_PATH, apply_migrations
from shared.provider_usage import openrouter_observation
from tests.modules.test_approval_effect_authorization import (
    _run_and_action,
    _approve,
    _commit_effect,
)
from tests.modules.test_provider_budget_evidence import paid, snapshot


def test_applied_064_upgrades_preserving_usage_and_old_writer_contract(
    tmp_path, monkeypatch
):
    old = tmp_path / "old-migrations"
    old.mkdir()
    for migration in MIGRATIONS_PATH.glob("*.sql"):
        if migration.name <= "064_provider_usage_observations.sql":
            shutil.copy2(migration, old / migration.name)
    monkeypatch.setattr("shared.db.migrations.MIGRATIONS_PATH", old)
    deps, run, action, spec = _run_and_action(tmp_path)
    approved = _approve(deps, run, action)["action"]
    action = deps.agent_actions.transition_agent_action_status(
        action_id=approved["id"], from_status="approved", to_status="executing"
    )
    authorization = _commit_effect(deps, run, action, spec)
    conn = get_connection()
    assert "credential_fingerprint" not in {
        row["name"]
        for row in conn.execute("PRAGMA table_info(provider_usage_requests)")
    }
    conn.execute(
        """INSERT INTO provider_usage_requests
           (call_id,tenant_id,workflow_id,action_id,execution_id,requested_model,request_hash,lease_token_hash,started_at)
           VALUES (?,?,?,?,?,?,?,?,datetime('now'))""",
        (
            "old-call",
            "client-a",
            run["id"],
            action["id"],
            authorization.execution_id,
            "provider/model",
            "a" * 64,
            hashlib.sha256(b"worker-a").hexdigest(),
        ),
    )
    conn.commit()
    deps.provider_usage.settle_request(
        tenant_id="client-a",
        workflow_id=run["id"],
        action_id=action["id"],
        execution_id=authorization.execution_id,
        call_id="old-call",
        observation=openrouter_observation(paid(), outcome="response"),
    )
    before_request = dict(
        conn.execute("SELECT * FROM provider_usage_requests").fetchone()
    )
    before_fee = dict(
        conn.execute("SELECT * FROM provider_usage_observations").fetchone()
    )
    database = conn.execute("PRAGMA database_list").fetchone()[2]
    deps.set_database_path(database)
    # This connection intentionally has no workflow_sha256 function registered.
    raw = sqlite3.connect(database)
    raw.row_factory = sqlite3.Row
    apply_migrations(raw, migrations_path=MIGRATIONS_PATH)
    after = dict(raw.execute("SELECT * FROM provider_usage_requests").fetchone())
    assert {key: after[key] for key in before_request} == before_request
    assert (
        after["credential_fingerprint"] is None
        and after["budget_observation_id"] is None
    )
    assert (
        dict(raw.execute("SELECT * FROM provider_usage_observations").fetchone())
        == before_fee
    )
    assert not raw.execute("SELECT 1 FROM provider_budget_declarations").fetchone()
    raw.close()
    usage = deps.provider_usage.get_summary(tenant_id="client-a", workflow_id=run["id"])
    assert usage["observed_charge"] == "0.125" and usage["budget"] is None
    with pytest.raises(sqlite3.IntegrityError):
        provider_budget.declare_budget(
            tenant_id="client-a",
            workflow_id=run["id"],
            ceiling="5",
            snapshot=snapshot(),
        )

"""A renewal command covers its exact expired and requested approvals only."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import json

import pytest

from application.services.agent_runtime.runtime import AgentRuntimeService
from domain.workflow.approval_serialization import (
    approval_envelope_from_payload,
    approval_envelope_payload,
    approval_envelope_digest,
)
from infrastructure.db.core.connection import get_connection
from infrastructure.db.workflow.semantic_validation import (
    validate_approval_bundles_locked,
)
from tests.modules.test_approval_effect_authorization import _run_and_action, _approve


@pytest.mark.parametrize(
    "corruption", [None, "delete-request", "wrong-expired-id", "changed-input"]
)
def test_renewal_history_reconstructs_both_approvals_and_rejects_substitution(
    tmp_path, monkeypatch, corruption
):
    deps, run, action, _ = _run_and_action(tmp_path)
    old = _approve(
        deps, run, action, occurred_at=datetime.now(timezone.utc) - timedelta(hours=1)
    )
    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability",
        lambda **_: pytest.fail("renewal dispatched an effect"),
    )
    result = AgentRuntimeService(deps=deps).step_once(
        run_id=run["id"], user_id="operator-a"
    )
    assert result.run["status"] == "paused"
    conn = get_connection()
    fresh = deps.agent_actions.get_agent_action(action_id=action["id"])
    assert fresh["approval_id"] != old["approval"]["approval_id"]
    if corruption:
        conn.execute("PRAGMA foreign_keys=OFF")
        event = conn.execute(
            "SELECT * FROM approval_events WHERE approval_id=?", (fresh["approval_id"],)
        ).fetchone()
        if corruption == "delete-request":
            conn.execute("DROP TRIGGER approval_events_no_delete")
            conn.execute(
                "DELETE FROM approval_events WHERE event_id=?", (event["event_id"],)
            )
        else:
            command = conn.execute(
                "SELECT * FROM approval_commands WHERE command_id=?",
                (event["command_id"],),
            ).fetchone()
            value = json.loads(command["result_json"])
            if corruption == "wrong-expired-id":
                value["expired_approval_id"] = "unrelated-old-approval"
            else:
                env = approval_envelope_from_payload(json.loads(event["envelope_json"]))
                changed = replace(
                    env, binding=replace(env.binding, input_hash="f" * 64)
                )
                payload = approval_envelope_payload(changed)
                digest = approval_envelope_digest(changed)
                value["approval"]["envelope"] = payload
                value["approval"]["envelope_digest"] = digest
                for table in ["approval_events", "approval_records"]:
                    conn.execute(f"DROP TRIGGER IF EXISTS {table}_no_update")
                    conn.execute(
                        f"UPDATE {table} SET envelope_json=?,envelope_digest=? WHERE approval_id=?",
                        (json.dumps(payload), digest, fresh["approval_id"]),
                    )
                conn.execute(
                    "UPDATE agent_actions SET approval_envelope_digest=? WHERE id=?",
                    (digest, action["id"]),
                )
            core = {k: v for k, v in value.items() if k != "result_hash"}
            digest = hashlib.sha256(
                json.dumps(
                    core,
                    sort_keys=True,
                    separators=(",", ":"),
                    ensure_ascii=False,
                    allow_nan=False,
                ).encode()
            ).hexdigest()
            value["result_hash"] = digest
            conn.execute("DROP TRIGGER approval_commands_no_update")
            conn.execute(
                "UPDATE approval_commands SET result_json=?,result_hash=?,request_hash=? WHERE command_id=?",
                (json.dumps(value), digest, digest, command["command_id"]),
            )
        conn.commit()
        with pytest.raises(ValueError):
            validate_approval_bundles_locked(
                conn, tenant_id=run["client_id"], workflow_id=run["id"]
            )
    else:
        validate_approval_bundles_locked(
            conn, tenant_id=run["client_id"], workflow_id=run["id"]
        )
    assert (
        conn.execute("SELECT count(*) FROM approval_effect_executions").fetchone()[0]
        == 0
    )
    assert (
        conn.execute("SELECT count(*) FROM provider_usage_requests").fetchone()[0] == 0
    )

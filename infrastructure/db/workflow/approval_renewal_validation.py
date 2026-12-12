"""Verify the exact two-approval mutation emitted by a renewal command."""

from dataclasses import replace
import hashlib
import json

from domain.workflow.approval import ApprovalStatus, transition_approval
from domain.workflow.approval_serialization import (
    approval_envelope_from_payload,
    approval_envelope_digest,
)


def renewal_command_covers_expiry(conn, event) -> bool:
    try:
        command = conn.execute(
            "SELECT * FROM approval_commands WHERE command_id=?", (event["command_id"],)
        ).fetchone()
        if not command or not (
            command["command_type"] == "request"
            and command["status"] == "committed"
            and command["authority_source"] == "approval-renewal-request"
            and command["authority_version"] == "v1"
            and event["status"] == "expired"
        ):
            return False
        siblings = conn.execute(
            "SELECT * FROM approval_events WHERE command_id=? ORDER BY event_index",
            (event["command_id"],),
        ).fetchall()
        if (
            len(siblings) != 2
            or siblings[0]["event_id"] != event["event_id"]
            or [r["event_index"] for r in siblings] != [0, 1]
        ):
            return False
        old = approval_envelope_from_payload(json.loads(siblings[0]["envelope_json"]))
        fresh = approval_envelope_from_payload(json.loads(siblings[1]["envelope_json"]))
        prior = conn.execute(
            "SELECT envelope_json FROM approval_events WHERE tenant_id=? AND workflow_id=? "
            "AND approval_id=? AND sequence=?",
            (
                event["tenant_id"],
                event["workflow_id"],
                event["approval_id"],
                event["sequence"] - 1,
            ),
        ).fetchone()
        if (
            not prior
            or transition_approval(
                approval_envelope_from_payload(json.loads(prior[0])),
                ApprovalStatus.EXPIRED,
                occurred_at=old.transitioned_at,
            )
            != old
        ):
            return False
        if not (
            fresh.status is ApprovalStatus.REQUESTED
            and siblings[1]["sequence"] == 1
            and fresh.binding.approval_id
            == command["approval_id"]
            != old.binding.approval_id
            and replace(
                fresh.binding,
                approval_id=old.binding.approval_id,
                requested_at=old.binding.requested_at,
                expires_at=old.binding.expires_at,
            )
            == old.binding
            and old.transitioned_at >= old.binding.expires_at
            and all(
                r["tenant_id"] == command["tenant_id"] == old.binding.tenant_id
                and r["workflow_id"]
                == command["workflow_id"]
                == old.binding.workflow_id
                and r["action_id"] == command["action_id"] == old.binding.action_id
                for r in siblings
            )
        ):
            return False
        result = json.loads(command["result_json"])
        core = {k: v for k, v in result.items() if k != "result_hash"}
        digest = hashlib.sha256(
            json.dumps(
                core,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode()
        ).hexdigest()
        return (
            set(core) == {"approval", "decision", "expired_approval_id"}
            and core["decision"] == "request"
            and core["expired_approval_id"] == old.binding.approval_id
            and core["approval"]["approval_id"] == fresh.binding.approval_id
            and core["approval"]["sequence"] == 1
            and core["approval"]["envelope"] == json.loads(siblings[1]["envelope_json"])
            and core["approval"]["envelope_digest"] == approval_envelope_digest(fresh)
            and digest
            == result["result_hash"]
            == command["result_hash"]
            == command["request_hash"]
        )
    except (ValueError, KeyError, TypeError):
        return False

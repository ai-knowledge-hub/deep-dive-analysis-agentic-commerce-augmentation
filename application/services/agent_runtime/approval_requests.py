"""Replace an elapsed request inside a fenced caller transaction; never approve."""

from datetime import datetime, timezone
import uuid
from domain.workflow.approval_errors import ApprovalRequestPersistenceError

from application.services.agent_runtime.approval_ledger import (
    get_authoritative_approval,
    build_action_approval_binding,
    _new_request,
    _mutation,
    _approval_projection,
    _hash_payload,
    _audit_events,
)
from application.services.agent_runtime.approval_registry import (
    prepare_action_for_exact_approval,
)
from application.services.agent_runtime.registry import get_capability_spec
from domain.workflow.approval import ApprovalStatus, transition_approval
from domain.workflow.approval_serialization import approval_envelope_from_payload


def replace_expired_request(*, deps, run, action, principal_id, idempotency_key):
    """Caller owns the write lock and proves no execution occurred for this action."""
    old = get_authoritative_approval(
        deps=deps,
        tenant_id=run["client_id"],
        workflow_id=run["id"],
        approval_id=action["approval_id"],
    )
    envelope = approval_envelope_from_payload(old["envelope"])
    now = datetime.now(timezone.utc)
    if (
        envelope.status not in {ApprovalStatus.REQUESTED, ApprovalStatus.APPROVED}
        or now < envelope.binding.expires_at
        or old["action_id"] != action["id"]
        or old["envelope_digest"] != action["approval_envelope_digest"]
    ):
        raise ValueError("Only an unchanged, elapsed approval can be renewed")
    prepared, _ = prepare_action_for_exact_approval(
        deps=deps,
        run=run,
        action=action,
        spec=get_capability_spec(action["capability_name"]),
    )
    binding = build_action_approval_binding(
        run=run,
        action=prepared,
        approval_id=old["approval_id"],
        requested_at=envelope.binding.requested_at,
        expires_at=envelope.binding.expires_at,
        native_target=envelope.binding.native_target,
    )
    if binding != envelope.binding:
        raise ValueError(
            "Action scope or authority changed; a separate recovery plan is required"
        )
    expired = transition_approval(envelope, ApprovalStatus.EXPIRED, occurred_at=now)
    fresh = _new_request(
        run=run,
        action=prepared,
        now=now,
        approval_id=str(uuid.uuid4()),
        ttl_seconds=None,
    )
    projection = _approval_projection(fresh, sequence=1)
    core = {
        "approval": projection,
        "decision": "request",
        "expired_approval_id": old["approval_id"],
    }
    command_id = str(uuid.uuid4())
    audits = []
    for item in (expired, fresh):
        audits.extend(
            _audit_events(
                run=run,
                action=action,
                command_id=command_id,
                envelope=item,
                envelope_digest=_approval_projection(item, sequence=1)[
                    "envelope_digest"
                ],
                operation="request",
                audit_context="approval_renewal",
            )
        )
    result = deps.approval_ledger.commit_approval_command(
        command_id=command_id,
        tenant_id=run["client_id"],
        workflow_id=run["id"],
        action_id=action["id"],
        approval_id=fresh.binding.approval_id,
        command_type="request",
        principal_type=run["principal_type"],
        principal_id=principal_id,
        authority_source="approval-renewal-request",
        authority_version="v1",
        idempotency_key=idempotency_key,
        request_hash=_hash_payload(core),
        received_at=now.isoformat(),
        completed_at=now.isoformat(),
        mutations=[
            _mutation(
                expired, sequence=old["sequence"] + 1, expected_sequence=old["sequence"]
            ),
            _mutation(fresh, sequence=1, expected_sequence=None),
        ],
        result={**core, "result_hash": _hash_payload(core)},
        expected_action_status="proposed",
        action_status=None,
        audit_events=audits,
    )
    if result["outcome"] != "committed":
        raise ApprovalRequestPersistenceError("Approval replacement did not commit")
    return {
        "approval_id": projection["approval_id"],
        "envelope_digest": projection["envelope_digest"],
        "expires_at": fresh.binding.expires_at.isoformat(),
        "command_id": command_id,
    }

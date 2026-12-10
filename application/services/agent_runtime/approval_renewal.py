"""Human review of elapsed approval, separate from approval and execution."""

from dataclasses import asdict
from datetime import datetime, timezone

from application.services.agent_runtime.approval_ledger import (
    get_authoritative_approval,
    build_action_approval_binding,
)
from application.services.agent_runtime.approval_requests import replace_expired_request
from application.services.agent_runtime.approval_registry import (
    prepare_action_for_exact_approval,
)
from application.services.agent_runtime.registry import (
    get_capability_spec,
    registry_contract_payload,
)
from application.services.conversation.operator_control_snapshot import (
    build_control_snapshot,
)
from domain.workflow.approval_serialization import approval_envelope_from_payload
from domain.workflow.operator_commands import canonical_digest


def review_approval_renewal(*, deps, run, owner, payload, completion_reader):
    scope = {
        "tenant_id": owner[0],
        "principal_id": owner[1],
        "workflow_id": run["id"],
        "action_id": payload["action_id"],
    }

    def source():
        current = deps.agent_runs.get_agent_run(run_id=run["id"], client_id=owner[0])
        action = deps.agent_actions.get_agent_action(
            action_id=scope["action_id"], client_id=owner[0]
        )
        if not action or action["agent_run_id"] != current["id"]:
            raise ValueError("Action does not belong to this saved run")
        prepared, authority = prepare_action_for_exact_approval(
            deps=deps,
            run=current,
            action=action,
            spec=get_capability_spec(action["capability_name"]),
        )
        approval = get_authoritative_approval(
            deps=deps,
            tenant_id=owner[0],
            workflow_id=run["id"],
            approval_id=action["approval_id"],
        )
        envelope = approval_envelope_from_payload(approval["envelope"])
        if (
            datetime.now(timezone.utc) < envelope.binding.expires_at
            or build_action_approval_binding(
                run=current,
                action=prepared,
                approval_id=approval["approval_id"],
                requested_at=envelope.binding.requested_at,
                expires_at=envelope.binding.expires_at,
                native_target=envelope.binding.native_target,
            )
            != envelope.binding
        ):
            raise ValueError(
                "Elapsed approval no longer matches current scope and authority"
            )
        snapshot = build_control_snapshot(
            deps=deps,
            tenant_id=owner[0],
            principal_id=owner[1],
            run_id=run["id"],
            completion_reader=completion_reader,
        )
        if not snapshot["completion_verified"]:
            raise ValueError("Completion authority must be verified")
        completion = snapshot["completion"]
        if (completion.get("authoritative_decision") or {}).get("status") not in {
            None,
            "incomplete",
        }:
            raise ValueError("Terminal completion authority cannot be reopened")
        return canonical_digest(
            {
                "snapshot": snapshot["snapshot_digest"],
                "authority": asdict(authority),
                "registry": registry_contract_payload(),
            }
        )

    if payload["operation"] == "approval_renewal_state":
        state = deps.approval_ledger.approval_renewal_state(**scope)
        if state["available"]:
            try:
                source()
            except ValueError as exc:
                return {"available": False, "reason": str(exc)}
        return state
    if payload["operation"] == "prepare_approval_renewal":
        return deps.approval_ledger.prepare_approval_renewal(**scope, source=source)
    return deps.approval_ledger.confirm_approval_renewal(
        **scope,
        source=source,
        proposal_id=payload["proposal_id"],
        proposal_digest=payload["proposal_digest"],
        replace_request=lambda key: replace_expired_request(
            deps=deps,
            run=deps.agent_runs.get_agent_run(run_id=run["id"]),
            action=deps.agent_actions.get_agent_action(action_id=scope["action_id"]),
            principal_id=owner[1],
            idempotency_key=key,
        ),
    )

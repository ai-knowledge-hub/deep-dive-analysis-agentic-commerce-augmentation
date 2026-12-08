"""Renew model access between actions without renewing action approval."""

from application.services.agent_runtime.approval_registry import (
    prepare_action_for_exact_approval,
)
from application.services.agent_runtime.registry import (
    get_capability_spec,
    registry_contract_payload,
)
from application.services.agent_runtime.policy import PolicyEnforcer
from application.services.conversation.operator_control_snapshot import (
    build_control_snapshot,
)
from application.services.provider_connections import run_provider_binding
from domain.workflow.operator_commands import canonical_digest


def review_connection_renewal(*, deps, run, owner, payload, completion_reader):
    original = run_provider_binding(deps, run, original=True)
    if original is None or run["principal_id"] != owner[1]:
        raise ValueError("Only the creating human may reconnect this saved run")
    session = deps.session_providers.state(owner=owner)
    if not session.get("connected"):
        raise ValueError("Connect a capped session and select the original model first")
    binding = deps.session_providers.binding(
        owner=owner, identity=session["connection_id"]
    )
    if any(binding[k] != original[k] for k in ("provider", "model")):
        raise ValueError("Reconnection must preserve the reviewed provider and model")
    credentials = deps.session_providers.credentials(
        tenant_id=owner[0], principal_id=owner[1], binding=binding
    )
    evidence = deps.provider_accounting.read_budget_evidence(credentials=credentials)

    def authorize():
        # Called inside the final storage transaction, including on receipt replay.
        if (
            deps.session_providers.binding(
                owner=owner, identity=binding["connection_id"]
            )
            != binding
        ):
            raise ValueError("Selected connection changed; review again")
        current = deps.agent_runs.get_agent_run(run_id=run["id"], client_id=owner[0])
        run_provider_binding(deps, current, original=True)

    def source(action_id):
        authorize()
        current = deps.agent_runs.get_agent_run(run_id=run["id"], client_id=owner[0])
        action = deps.agent_actions.get_agent_action(
            action_id=action_id, client_id=owner[0]
        )
        spec = get_capability_spec(action["capability_name"])
        prepared, authority = prepare_action_for_exact_approval(
            deps=deps, run=current, action=action, spec=spec
        )
        PolicyEnforcer().validate_action_preflight(
            run=current, action=prepared, spec=spec
        )
        snapshot = build_control_snapshot(
            deps=deps,
            completion_reader=completion_reader,
            tenant_id=owner[0],
            principal_id=owner[1],
            run_id=run["id"],
        )
        if not snapshot["completion_verified"]:
            raise ValueError(
                "Completion authority must be verified before reconnecting"
            )
        return canonical_digest(
            {
                "control": snapshot["snapshot_digest"],
                "registry": registry_contract_payload(),
                "inputs": prepared["inputs"],
                "capability": authority.capability_contract_json,
            }
        )

    method = (
        deps.provider_usage.prepare_connection_renewal
        if payload["operation"] == "prepare_connection_renewal"
        else deps.provider_usage.confirm_connection_renewal
    )
    return method(
        tenant_id=owner[0],
        workflow_id=run["id"],
        action_id=payload["action_id"],
        principal_id=owner[1],
        binding=binding,
        snapshot=evidence,
        source=source,
        authorize=authorize,
        **(
            {k: payload[k] for k in ("proposal_id", "proposal_digest")}
            if payload["operation"] == "confirm_connection_renewal"
            else {}
        ),
    )

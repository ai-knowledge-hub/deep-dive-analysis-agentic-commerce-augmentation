"""Fresh human authority for the missing work of one checkpointed effect."""

from application.services.agent_runtime.approval_authorization import (
    validate_original_checkpoint_approval,
)
from application.services.agent_runtime.registry import get_capability_spec
from application.services.agent_runtime.policy import PolicyEnforcer
from application.services.provider_connections import run_provider_binding


def review_reauthorization(*, deps, run, owner, payload):
    original = run_provider_binding(deps, run, original=True)
    if original is None or run["principal_id"] != owner[1] or run["status"] != "paused":
        raise ValueError(
            "Only the creating human may reauthorize a saved session action"
        )
    session = deps.session_providers.state(owner=owner)
    if not session.get("connected"):
        raise ValueError(
            "Connect a fresh capped session and select the original model first"
        )
    binding = deps.session_providers.binding(
        owner=owner, identity=session["connection_id"]
    )
    if (
        binding["provider"] != original["provider"]
        or binding["model"] != original["model"]
    ):
        raise ValueError("Select the original reviewed provider and model for recovery")
    credentials = deps.session_providers.credentials(
        tenant_id=owner[0], principal_id=owner[1], binding=binding
    )
    snapshot = deps.provider_accounting.read_budget_evidence(credentials=credentials)

    def authorize(current, action, effect):
        current = deps.agent_runs.get_agent_run(
            run_id=current["id"], client_id=owner[0]
        )
        action = deps.agent_actions.get_agent_action(
            action_id=action["id"], client_id=owner[0]
        )
        run_provider_binding(deps, current, original=True)
        spec = get_capability_spec(action["capability_name"])
        if (
            current["run_mode"] != "auto_execute_safe"
            or spec.name != "freeze_retrieval_protocol"
        ):
            raise ValueError("Unsupported recovery mode")
        auth = validate_original_checkpoint_approval(
            deps=deps, run=current, action=action, spec=spec, effect=dict(effect)
        )
        policy = PolicyEnforcer()
        policy.validate_action_preflight(run=current, action=action, spec=spec)
        policy.validate_action_execution(
            run=current,
            action=action,
            spec=spec,
            all_actions=deps.agent_actions.list_agent_actions(
                agent_run_id=current["id"], limit=500
            ),
            inputs=action["inputs"],
            approval_authorized=auth is not None,
        )
        return auth

    operation = payload["operation"]
    method = (
        deps.provider_usage.prepare_reauthorization
        if operation == "prepare_reauthorization"
        else deps.provider_usage.confirm_reauthorization
    )
    return method(
        tenant_id=owner[0],
        workflow_id=run["id"],
        action_id=payload["action_id"],
        principal_id=owner[1],
        binding=binding,
        snapshot=snapshot,
        authorize=authorize,
        **(
            {k: payload[k] for k in ("proposal_id", "proposal_digest")}
            if operation == "confirm_reauthorization"
            else {}
        ),
    )

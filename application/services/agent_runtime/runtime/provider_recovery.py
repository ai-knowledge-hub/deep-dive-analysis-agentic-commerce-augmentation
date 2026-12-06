"""Explicit continuation of a nonterminal, checkpoint-paused research effect."""

from dataclasses import replace

from application.services.agent_runtime.approval_authorization import (
    validate_exact_action_approval,
)
from application.services.agent_runtime.registry import get_capability_spec
from application.services.agent_runtime.policy import PolicyEnforcer
from application.services.provider_connections import (
    run_provider_binding,
    require_run_provider,
)


def scope(authorization):
    return dict(
        tenant_id=authorization.binding.tenant_id,
        workflow_id=authorization.binding.workflow_id,
        action_id=authorization.binding.action_id,
        execution_id=authorization.execution_id,
    )


def continue_checkpoint(
    *, deps, run, action_id, checkpoint_digest, lock_token, user_id
):
    if run["principal_id"] != "human:" + str(user_id) or run.get("status") != "paused":
        raise ValueError("Only the creating human may continue a checkpoint-paused run")
    require_run_provider(deps, run)
    binding = run_provider_binding(deps, run)
    if binding is None:
        raise ValueError("Checkpoint continuation requires its reviewed session")
    state = deps.provider_usage.checkpoint_state(
        tenant_id=run["client_id"], workflow_id=run["id"], action_id=action_id
    )
    if not state.get("available"):
        raise ValueError(state.get("reason", "Checkpoint unavailable"))
    credentials = deps.session_providers.credentials(
        tenant_id=run["client_id"], principal_id=run["principal_id"], binding=binding
    )
    snapshot = deps.provider_accounting.read_budget_evidence(credentials=credentials)

    def authorize():
        current = deps.agent_runs.get_agent_run(
            run_id=run["id"], client_id=run["client_id"]
        )
        action = deps.agent_actions.get_agent_action(
            action_id=action_id, client_id=run["client_id"]
        )
        spec = get_capability_spec(action["capability_name"])
        if (
            current["run_mode"] != "auto_execute_safe"
            or spec.name != "freeze_retrieval_protocol"
        ):
            raise ValueError("Unsupported checkpoint continuation mode")
        authorization = validate_exact_action_approval(
            deps=deps, run=current, action=action, spec=spec
        )
        if authorization is None:
            raise ValueError("Checkpoint requires an active exact approval")
        policy = PolicyEnforcer()
        policy.validate_action_preflight(run=current, action=action, spec=spec)
        policy.validate_action_execution(
            run=current,
            action=action,
            spec=spec,
            all_actions=deps.agent_actions.list_agent_actions(
                agent_run_id=run["id"], limit=500
            ),
            inputs=action["inputs"],
            approval_authorized=True,
        )
        return replace(authorization, execution_id=state["execution_id"])

    return deps.provider_usage.resume_checkpoint(
        tenant_id=run["client_id"],
        workflow_id=run["id"],
        action_id=action_id,
        execution_id=state["execution_id"],
        checkpoint_digest=checkpoint_digest,
        lock_token=lock_token,
        principal_id=run["principal_id"],
        snapshot=snapshot,
        authorize=authorize,
    )

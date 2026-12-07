"""Capability execution with exact governed-effect authorization."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict

from application.ports.deps import AppDeps
from application.services.agent_runtime.harness_posture import (
    HarnessPostureError,
    validate_harness_memory_policy,
)
from application.services.agent_runtime.registry import get_harness_profile
from application.services.agent_runtime.runtime.errors import AgentRuntimeError
from application.services.provider_connections import run_provider_scope
from application.services.agent_runtime.approval_authorization import (
    ExactApprovalAuthorization,
    complete_authorized_effect,
    commit_pre_effect_authorization,
    validate_exact_action_approval,
    _authorization_from_effect_start,
)
from application.services.agent_runtime.capabilities import (
    CapabilityContext,
    CapabilityExecutionError,
)
from application.services.agent_runtime.registry import CapabilitySpec, validate_outputs
from application.services.agent_runtime.runtime.execution import (
    execute_runtime_capability,
)
from application.services.agent_runtime.runtime.payloads import hash_payload
from application.services.agent_runtime.runtime.provider_usage import (
    observe_authorized_requests,
)
from application.services.agent_runtime.approval_authorization import (
    validate_checkpoint_approval,
)


@dataclass
class AuthorizedExecutionState:
    authorization: ExactApprovalAuthorization | None = None
    phase: str = "admission"
    effect_invoked: bool = False
    resume_execution_id: str | None = None


def prepare_authorized_inputs(*, deps, run, action, spec, policy, state):
    if not spec:
        raise AgentRuntimeError(
            f"Unsupported capability: {action.get('capability_name')}"
        )
    try:
        validate_harness_memory_policy(
            harness_profile=get_harness_profile(run.get("harness_id")) or {},
            allowed_capabilities=[spec.name],
        )
    except HarnessPostureError as exc:
        raise AgentRuntimeError(str(exc)) from exc
    action_inputs = dict(action.get("inputs") or {})
    policy.validate_action_preflight(run=run, action=action, spec=spec)
    validator = (
        validate_checkpoint_approval
        if state.resume_execution_id is not None
        else validate_exact_action_approval
    )
    state.authorization = validator(
        deps=deps,
        run=run,
        action=action,
        spec=spec,
    )
    inputs = (
        action_inputs
        if state.authorization is not None
        else spec.normalize_inputs(action_inputs)
    )
    policy.validate_action_execution(
        run=run,
        action=action,
        spec=spec,
        inputs=inputs,
        all_actions=deps.agent_actions.list_agent_actions(
            agent_run_id=run["id"], limit=500
        ),
        approval_authorized=state.authorization is not None,
    )
    return inputs


def execute_with_exact_authorization(
    *,
    deps: AppDeps,
    run: Dict[str, Any],
    action: Dict[str, Any],
    spec: CapabilitySpec,
    inputs: Dict[str, Any],
    lock_token: str,
    user_id: str | None,
    state: AuthorizedExecutionState,
) -> Dict[str, Any]:
    state.phase = "pre_effect"
    if state.resume_execution_id is not None:
        current = validate_checkpoint_approval(
            deps=deps, run=run, action=action, spec=spec
        )
        if current is None:
            raise CapabilityExecutionError(
                "Checkpoint continuation requires exact approval"
            )
        execution = deps.approval_ledger.get_effect_execution_for_action(
            action_id=action["id"], tenant_id=run["client_id"], workflow_id=run["id"]
        )
        restored = _authorization_from_effect_start(
            deps=deps, execution=execution or {}
        )
        if restored.execution_id != state.resume_execution_id:
            raise CapabilityExecutionError("Checkpoint effect identity changed")
        if (
            current.envelope_digest != restored.envelope_digest
            or current.authorization_source_digest
            != restored.authorization_source_digest
        ):
            raise CapabilityExecutionError(
                "Checkpoint authority differs from the original effect"
            )
        state.authorization = restored
    else:
        state.authorization = commit_pre_effect_authorization(
            deps=deps,
            run=run,
            action=action,
            spec=spec,
            executable_inputs=inputs,
            lock_token=lock_token,
        )
    state.effect_invoked = True
    with (
        run_provider_scope(deps, run),
        observe_authorized_requests(
            deps=deps,
            authorization=state.authorization,
            lock_token=lock_token,
            checkpointed=spec.name == "freeze_retrieval_protocol"
            and bool((run.get("objective") or {}).get("provider_connection")),
        ),
    ):
        outputs = _invoke_capability(
            deps=deps,
            run=run,
            user_id=user_id,
            state=state,
            spec=spec,
            inputs=inputs,
        )
    if state.authorization is None:
        output_errors = validate_outputs(spec, outputs)
        if output_errors:
            raise CapabilityExecutionError("; ".join(output_errors))
    complete_authorized_effect(
        deps=deps,
        run=run,
        action=action,
        authorization=state.authorization,
        outputs=outputs,
        outputs_hash=hash_payload(outputs),
        host_completed=True,
    )
    return outputs


def _invoke_capability(*, deps, run, user_id, state, spec, inputs):
    return execute_runtime_capability(
        deps=deps,
        context=CapabilityContext(
            client_id=str(run.get("client_id") or ""),
            user_id=user_id,
            agent_action_id=(
                state.authorization.binding.action_id
                if state.authorization is not None
                else None
            ),
            approval_id=(
                state.authorization.approval_id
                if state.authorization is not None
                else None
            ),
            effect_idempotency_key=(
                state.authorization.effect_idempotency_key
                if state.authorization is not None
                else None
            ),
            approval_effect_execution_id=(
                state.authorization.execution_id
                if state.authorization is not None
                else None
            ),
        ),
        capability_name=spec.name,
        inputs=inputs,
    )


__all__ = ["AuthorizedExecutionState", "execute_with_exact_authorization"]

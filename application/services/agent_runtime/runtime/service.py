from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Dict, Optional

from application.ports.deps import AppDeps
from .completion import synchronize_run
from application.services.agent_runtime.capabilities import CapabilityExecutionError
from application.services.agent_runtime.approval_authorization import (
    ApprovalAuthorizationError,
    validate_exact_action_approval,
)
from application.services.agent_runtime.runtime.authorized_execution import (
    AuthorizedExecutionState,
    execute_with_exact_authorization,
)
from application.services.agent_runtime.runtime.audit import record_action_event
from application.services.agent_runtime.runtime.action_claims import (
    claim_next_approved_action,
)
from application.services.agent_runtime.runtime.failures import (
    capability_error_code,
    record_approval_authorization_failure,
    record_capability_failure,
    record_policy_failure_and_stop,
    record_runtime_failure,
)
from application.services.agent_runtime.runtime.errors import (
    AgentRuntimeError,
    NoApprovedActionError,
    PlanOnlyModeError,
    RunBusyError,
    RunNotFoundError,
)
from application.services.agent_runtime.runtime.controls import (
    cancel_run_control,
    pause_run_control,
    start_run_control,
    require_step_access,
)
from application.services.agent_runtime.runtime.payloads import hash_payload
from application.services.agent_runtime.runtime.status import (
    apply_stopping_condition,
    compute_next_run_status,
)
from application.services.agent_runtime.harness_posture import (
    HarnessPostureError,
    validate_harness_memory_policy,
)
from application.services.agent_runtime.policy import PolicyEnforcer, PolicyError
from application.services.agent_runtime.registry import (
    get_capability_spec,
    get_harness_profile,
    next_state_for_capability,
)


_TERMINAL_STATUSES = {"canceled", "cancelled", "completed", "failed"}


@dataclass(frozen=True)
class RuntimeResult:
    run: Dict[str, Any]
    action: Optional[Dict[str, Any]] = None
    message: Optional[str] = None


class AgentRuntimeService:
    def __init__(
        self,
        *,
        deps: AppDeps,
        lock_ttl_seconds: int = 30,
        completion_coordinator: Any | None = None,
    ) -> None:
        self._deps = deps
        self._lock_ttl_seconds = max(5, int(lock_ttl_seconds))
        self._policy = PolicyEnforcer()
        self._completion_coordinator = completion_coordinator

    def start_run(self, *, run_id: str) -> RuntimeResult:
        run, message = start_run_control(self, run_id)
        return RuntimeResult(run=run, message=message)

    def pause_run(self, *, run_id: str) -> RuntimeResult:
        return RuntimeResult(run=pause_run_control(self, run_id))

    def cancel_run(self, *, run_id: str) -> RuntimeResult:
        return RuntimeResult(run=cancel_run_control(self, run_id))

    def step_once(
        self, *, run_id: str, user_id: Optional[str], expected_action_id=None
    ) -> RuntimeResult:
        run = self._require_run(run_id)
        require_step_access(self._deps, run)

        lock_token = str(uuid.uuid4())
        acquired = self._deps.agent_runs.acquire_run_lock(
            run_id=run_id,
            lock_token=lock_token,
            ttl_seconds=self._lock_ttl_seconds,
        )
        if not acquired:
            raise RunBusyError("Run is currently busy; try again shortly.")

        try:
            self._deps.agent_runs.heartbeat_run_lock(
                run_id=run_id,
                lock_token=lock_token,
                ttl_seconds=self._lock_ttl_seconds,
            )
            if self._completion_coordinator is not None:
                synchronized = synchronize_run(
                    self._deps,
                    self._completion_coordinator,
                    run_id=run_id,
                    lock_token=lock_token,
                )
                if str(synchronized.get("status") or "").lower() in _TERMINAL_STATUSES:
                    return RuntimeResult(run=synchronized)
                run = synchronized
            stop = apply_stopping_condition(deps=self._deps, run=run)
            if stop:
                raise NoApprovedActionError(stop.note)
            require_step_access(self._deps, run)
            action = claim_next_approved_action(
                deps=self._deps, run_id=run_id, expected_action_id=expected_action_id
            )
            if not action:
                if run.get("completion_projection_is_current") is True:
                    raise NoApprovedActionError("No approved action to execute")
                status = compute_next_run_status(
                    deps=self._deps, run=run, run_id=run_id
                )
                self._deps.agent_runs.update_agent_run(
                    run_id=run_id,
                    status=status,
                    error=None,
                )
                raise NoApprovedActionError("No approved action to execute")
            self._deps.agent_runs.update_agent_run(
                run_id=run_id, status="running", error=None
            )
            record_action_event(
                deps=self._deps,
                run_id=run_id,
                action=action,
                event_type="action_executing",
                status="executing",
                note=action.get("rationale"),
            )

            capability_name = str(action.get("capability_name") or "")
            spec = get_capability_spec(capability_name)
            all_actions = self._deps.agent_actions.list_agent_actions(
                agent_run_id=run_id, limit=500
            )
            execution_state = AuthorizedExecutionState()
            try:
                if not spec:
                    raise AgentRuntimeError(
                        f"Unsupported capability: {capability_name}"
                    )
                try:
                    validate_harness_memory_policy(
                        harness_profile=get_harness_profile(run.get("harness_id"))
                        or {},
                        allowed_capabilities=[capability_name],
                    )
                except HarnessPostureError as exc:
                    raise AgentRuntimeError(str(exc)) from exc
                action_inputs = dict(action.get("inputs") or {})
                self._policy.validate_action_preflight(
                    run=run, action=action, spec=spec
                )
                execution_state.authorization = validate_exact_action_approval(
                    deps=self._deps,
                    run=run,
                    action=action,
                    spec=spec,
                )
                inputs = (
                    action_inputs
                    if execution_state.authorization is not None
                    else spec.normalize_inputs(action_inputs)
                )
                self._policy.validate_action_execution(
                    run=run,
                    action=action,
                    spec=spec,
                    all_actions=all_actions,
                    inputs=inputs,
                    approval_authorized=execution_state.authorization is not None,
                )
                with self._deps.agent_runs.maintain_run_lock(
                    run_id=run_id,
                    lock_token=lock_token,
                    ttl_seconds=self._lock_ttl_seconds,
                ) as lease_owned:
                    outputs = execute_with_exact_authorization(
                        deps=self._deps,
                        run=run,
                        action=action,
                        spec=spec,
                        inputs=inputs,
                        lock_token=lock_token,
                        user_id=user_id,
                        state=execution_state,
                    )
            except ApprovalAuthorizationError as exc:
                record_approval_authorization_failure(
                    deps=self._deps,
                    run=run,
                    action=action,
                    error=exc,
                    state=execution_state,
                )
                raise AgentRuntimeError(str(exc)) from exc
            except PolicyError as exc:
                stop = record_policy_failure_and_stop(
                    deps=self._deps,
                    run=run,
                    action=action,
                    error=str(exc),
                )
                if stop:
                    raise AgentRuntimeError(stop.note) from exc
                self._deps.agent_runs.update_agent_run(
                    run_id=run_id,
                    status="failed",
                    error=str(exc),
                )
                raise AgentRuntimeError(str(exc)) from exc
            except AgentRuntimeError as exc:
                record_runtime_failure(
                    deps=self._deps,
                    run=run,
                    action=action,
                    error=str(exc),
                )
                raise AgentRuntimeError(str(exc)) from exc
            except CapabilityExecutionError as exc:
                record_capability_failure(
                    deps=self._deps,
                    run=run,
                    action=action,
                    state=execution_state,
                    error=str(exc),
                    error_code="capability_execution_error",
                )
                raise
            except ValueError as exc:
                record_capability_failure(
                    deps=self._deps,
                    run=run,
                    action=action,
                    state=execution_state,
                    error=str(exc),
                    error_code=capability_error_code(exc),
                )
                raise CapabilityExecutionError(str(exc)) from exc
            except Exception as exc:
                # Once exact authorization has committed, any unexpected failure
                # may have happened after the external effect was invoked. Fail
                # closed and preserve the durable effect as uncertain so receipt
                # reconciliation, rather than an unsafe retry, owns recovery.
                record_capability_failure(
                    deps=self._deps,
                    run=run,
                    action=action,
                    state=execution_state,
                    error=str(exc),
                    error_code="unexpected_capability_failure",
                )
                raise CapabilityExecutionError(str(exc)) from exc

            if not lease_owned() or not self._deps.agent_runs.heartbeat_run_lock(
                run_id=run_id, lock_token=lock_token, ttl_seconds=self._lock_ttl_seconds
            ):
                raise RunBusyError("Execution lease was lost; reconcile recorded work.")
            if execution_state.authorization is None:
                executed = self._deps.agent_actions.update_agent_action_status(
                    action_id=str(action.get("id") or ""),
                    status="executed",
                    outputs=outputs,
                    outputs_hash=hash_payload(outputs),
                )
                record_action_event(
                    deps=self._deps,
                    run_id=run_id,
                    action=executed or action,
                    event_type="action_executed",
                    status="executed",
                    note=(executed or action).get("rationale"),
                )
            else:
                executed = self._deps.agent_actions.get_agent_action(
                    action_id=str(action.get("id") or ""),
                    client_id=str(run.get("client_id") or ""),
                )
            if self._completion_coordinator is not None:
                updated_run = synchronize_run(
                    self._deps,
                    self._completion_coordinator,
                    run_id=run_id,
                    lock_token=lock_token,
                )
            else:
                next_state = next_state_for_capability(capability_name)
                if next_state:
                    self._deps.agent_runs.update_agent_run(
                        run_id=run_id, state=next_state
                    )
                refreshed_run = self._require_run(run_id)
                status = compute_next_run_status(
                    deps=self._deps, run=refreshed_run, run_id=run_id
                )
                updated_run = self._deps.agent_runs.update_agent_run(
                    run_id=run_id,
                    status=status,
                    error=None,
                )
            return RuntimeResult(
                run=updated_run or self._require_run(run_id), action=executed
            )
        finally:
            self._deps.agent_runs.release_run_lock(run_id=run_id, lock_token=lock_token)

    def reconcile_run_status(self, *, run_id: str) -> RuntimeResult:
        run = self._require_run(run_id)
        if self._normalized_status(run) in _TERMINAL_STATUSES:
            return RuntimeResult(run=run)
        if run.get("completion_projection_is_current") is True:
            return RuntimeResult(run=run)
        actions = self._deps.agent_actions.list_agent_actions(
            agent_run_id=run_id, limit=501
        )
        if len(actions) > 500:
            return RuntimeResult(
                run=run,
                message="Action status evidence exceeds the reconciliation safety bound.",
            )
        expected = tuple(
            (action["id"], action["status"])
            for action in sorted(actions, key=lambda action: action["id"])
        )
        status = compute_next_run_status(deps=self._deps, run=run, run_id=run_id)
        updated = self._deps.agent_runs.transition_agent_run_status(
            run_id=run_id,
            expected_statuses=(str(run["status"]),),
            expected_action_statuses=expected,
            status=status,
            error=None if status != "failed" else run.get("error"),
        )
        return RuntimeResult(run=updated or self._require_run(run_id))

    def _require_run(self, run_id: str) -> Dict[str, Any]:
        run = self._deps.agent_runs.get_agent_run(run_id=run_id)
        if not run:
            raise RunNotFoundError("Agent run not found")
        return run

    def _transition_run(
        self,
        run: Dict[str, Any],
        *,
        status: str,
        action: str,
        error: Any = None,
    ) -> Dict[str, Any]:
        updated = self._deps.agent_runs.transition_agent_run_status(
            run_id=str(run.get("id") or ""),
            expected_statuses=(str(run.get("status") or ""),),
            status=status,
            error=error,
        )
        if updated is None:
            raise AgentRuntimeError(f"Run status changed while it was being {action}")
        return updated

    def _normalized_status(self, run: Dict[str, Any]) -> str:
        status = str(run.get("status") or "").strip().lower()
        return "canceled" if status == "cancelled" else status

    def _assert_not_terminal(self, run: Dict[str, Any], *, action: str) -> None:
        if self._normalized_status(run) in _TERMINAL_STATUSES:
            raise AgentRuntimeError(f"Terminal runs cannot be {action}")


__all__ = [
    "AgentRuntimeService",
    "AgentRuntimeError",
    "RunNotFoundError",
    "PlanOnlyModeError",
    "RunBusyError",
    "NoApprovedActionError",
    "RuntimeResult",
]

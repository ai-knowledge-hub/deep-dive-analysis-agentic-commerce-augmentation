"""Run lifecycle controls kept separate from the execution loop."""

from __future__ import annotations

from typing import Any

from application.services.agent_runtime.runtime.audit import record_run_event
from application.services.agent_runtime.runtime.errors import (
    AgentRuntimeError,
    PlanOnlyModeError,
)
from application.services.provider_connections import (
    require_run_provider,
    run_provider_binding,
)
from application.services.agent_runtime.runtime.status import (
    record_operator_pause_condition,
)
from application.services.agent_runtime.registry import run_mode_supported
from domain.workflow.provider_errors import ProviderCheckpointPending


def normalized_run_status(run):
    status = str(run.get("status") or "").strip().lower()
    return "canceled" if status == "cancelled" else status


def require_connection_owner(deps, run, owner):
    """Compatibility callers cannot turn a retained credential into authority."""
    try:
        binding = run_provider_binding(deps, run)
        if binding is not None and (
            owner is None
            or owner[:2] != (run["client_id"], run["principal_id"])
            or deps.session_providers.state(owner=owner).get("connection_id")
            != binding["connection_id"]
        ):
            raise ValueError(
                "Session-connected runs require the authenticated provider endpoint "
                "and its authorized connection owner"
            )
    except ValueError as error:
        raise AgentRuntimeError(str(error)) from None


def require_step_access(deps, run, provider_owner=None, checkpoint_digest=None):
    # A continuation skips ordinary paused-status checks, never login ownership.
    require_connection_owner(deps, run, provider_owner)
    if checkpoint_digest is not None:
        return
    mode = str(run.get("run_mode") or "plan_only").strip().lower()
    if not run_mode_supported(mode):
        raise AgentRuntimeError(f"Unsupported run_mode: {mode}")
    if mode == "plan_only":
        raise PlanOnlyModeError("Run is plan-only. Switch mode to execute steps.")
    if str(run.get("status") or "").strip().lower() in {
        "canceled",
        "cancelled",
        "completed",
        "failed",
        "paused",
    }:
        raise AgentRuntimeError("Run is not executable in its current status")
    try:
        require_run_provider(deps, run)
    except ValueError as error:
        raise AgentRuntimeError(str(error)) from None


def start_run_control(service: Any, run_id: str) -> tuple[dict[str, Any], str | None]:
    run = service._require_run(run_id)
    service._assert_not_terminal(run, action="started")
    if run.get("status") == "paused" and run.get("error") == str(
        ProviderCheckpointPending()
    ):
        raise AgentRuntimeError("Continue the exact saved action from its checkpoint")
    run_mode = str(run.get("run_mode") or "plan_only").strip().lower()
    if not run_mode_supported(run_mode):
        raise AgentRuntimeError(f"Unsupported run_mode: {run_mode}")
    if run_mode == "plan_only":
        updated = transition_run(service, run, status="planned", action="started")
        return updated or run, (
            "Run is in plan-only mode. Actions can be approved/rejected but not "
            "executed."
        )
    updated = transition_run(service, run, status="running", action="started")
    record_run_event(
        deps=service._deps,
        run_id=run_id,
        sequence=0,
        event_type="run_started",
        status="running",
        note="Run started",
    )
    return updated or run, None


def pause_run_control(service: Any, run_id: str) -> dict[str, Any]:
    run = service._require_run(run_id)
    service._assert_not_terminal(run, action="paused")
    updated = transition_run(
        service, run, status="paused", action="paused", error=run.get("error")
    )
    record_run_event(
        deps=service._deps,
        run_id=run_id,
        sequence=0,
        event_type="run_paused",
        status="paused",
        note="Run paused",
    )
    record_operator_pause_condition(deps=service._deps, run=updated or run)
    return updated or run


def cancel_run_control(service: Any, run_id: str) -> dict[str, Any]:
    run = service._require_run(run_id)
    if normalized_run_status(run) in {"canceled", "completed", "failed"}:
        raise AgentRuntimeError("Run is already terminal")
    updated = transition_run(service, run, status="canceled", action="canceled")
    record_run_event(
        deps=service._deps,
        run_id=run_id,
        sequence=0,
        event_type="run_canceled",
        status="canceled",
        note="Run canceled",
    )
    return updated or run


__all__ = ["cancel_run_control", "pause_run_control", "start_run_control"]


def transition_run(
    service,
    run: dict[str, Any],
    *,
    status: str,
    action: str,
    error: Any = None,
) -> dict[str, Any]:
    updated = service._deps.agent_runs.transition_agent_run_status(
        run_id=str(run.get("id") or ""),
        expected_statuses=(str(run.get("status") or ""),),
        status=status,
        error=error,
    )
    if updated is None:
        raise AgentRuntimeError(f"Run status changed while it was being {action}")
    return updated

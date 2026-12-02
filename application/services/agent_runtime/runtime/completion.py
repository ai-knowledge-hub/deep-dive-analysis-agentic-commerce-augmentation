"""Keep a recoverable result failure visible without rewriting its effect."""

from application.services.agent_runtime.runtime.errors import AgentRuntimeError
from application.services.workflow_outcomes.contracts import OutcomeLedgerConflict


def synchronize_run(deps, coordinator, *, run_id: str, lock_token: str):
    try:
        return coordinator.synchronize_run(run_id=run_id, lock_token=lock_token)
    except OutcomeLedgerConflict as exc:
        message = f"Saved work needs result reconciliation. Recorded effects must not be repeated. {exc}"
        deps.agent_runs.record_run_recovery_error(
            run_id=run_id, lock_token=lock_token, error=message
        )
        raise AgentRuntimeError(message) from exc

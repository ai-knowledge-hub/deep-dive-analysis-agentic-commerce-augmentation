"""Test-only host helper for completing a governed sequential run."""

import pytest

from api.composition import default_deps
from api.runtime_composition import default_completion_coordinator
from application.services.agent_runtime.approval_ledger import (
    issue_action_approval_command,
)
from application.services.agent_runtime.runtime import AgentRuntimeService
from tests.modules.approval_effect_support import approval_authority


def complete_governed_run(run_id: str, monkeypatch) -> None:
    deps = default_deps()
    action = deps.agent_actions.list_agent_actions(agent_run_id=run_id, limit=1)[0]
    run = deps.agent_runs.get_agent_run(run_id=run_id)
    issue_action_approval_command(
        deps=deps,
        run=run,
        action=action,
        command_type="approve",
        approving_authority=approval_authority(),
        idempotency_key=f"test-approval:{action['id']}",
    )
    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability",
        lambda **_: {"metric_id": "test-metric", "variant_id": "test-variant"},
    )
    executed = AgentRuntimeService(deps=deps).step_once(
        run_id=run_id, user_id="operator-a"
    )
    assert executed.action["status"] == "executed"
    assert executed.action["approval_id"]
    lock_token = f"test-completion:{run_id}"
    assert deps.agent_runs.acquire_run_lock(
        run_id=run_id, lock_token=lock_token, ttl_seconds=30
    )
    deps.agent_runs.update_agent_run(run_id=run_id, status="running")
    default_completion_coordinator(deps).synchronize_run(
        run_id=run_id, lock_token=lock_token
    )


@pytest.fixture
def execution_experiment(client):
    deps = default_deps()
    deps.clients.create_brand(
        brand_id="receipt-brand", client_id="client-a", name="Receipt brand"
    )
    deps.clients.create_product(
        product_id="receipt-product", brand_id="receipt-brand", name="Receipt product"
    )
    return deps.experiments.create_experiment(
        client_id="client-a", product_id="receipt-product", name="Receipt execution"
    )["id"]


__all__ = ["complete_governed_run", "execution_experiment"]

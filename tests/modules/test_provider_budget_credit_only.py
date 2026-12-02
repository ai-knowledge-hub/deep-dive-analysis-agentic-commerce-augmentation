"""Credit-only evidence cannot certify BYOK routing or external invoices."""

from datetime import datetime, timezone
import json

import pytest

from application.services.agent_runtime.runtime import AgentRuntimeError
from application.services.agent_runtime.capabilities import CapabilityExecutionError
from domain.workflow.provider_budget import declaration_credit_only, key_blockers
import infrastructure.db.agent.provider_budget as provider_budget
from infrastructure.db.core.connection import get_connection
from scripts.ops import provider_budget_evidence as command
from tests.modules.test_provider_budget_evidence import (
    budgeted_run as budgeted_run,
    workspace_api as workspace_api,
    snapshot,
    paid,
    terminal,
)
from tests.modules.test_phase2_pilot_recovery import supervised_run
from tests.test_operator_conversation_api import TENANT, _post


credit_only = pytest.mark.parametrize("budgeted_run", [True], indirect=True)


@credit_only
def test_credit_only_dispatch_seal_and_read_require_non_byok_receipts(budgeted_run):
    client, deps, run, _, declaration, state, _, execute = budgeted_run
    assert declaration["contract"] == "provider-budget-declaration.v2"
    assert declaration["budget_policy"] == "openrouter_credits_only"
    assert declaration["external_provider_cost_covered"] is False
    assert declaration["initial_key_evidence"]["include_byok_in_limit"] is False
    execute([paid()])
    terminal(deps, run)
    outcome = provider_budget.seal_budget(
        tenant_id=TENANT,
        workflow_id=run["id"],
        snapshot=snapshot(usage="0.125", include_byok_in_limit=False),
    )
    assert outcome["contract"] == "provider-budget-outcome.v2"
    assert outcome["request_charge"] == outcome["provider_key_usage"] == "0.125"
    assert outcome["external_provider_cost_covered"] is False
    assert outcome["hard_spend_cap_certified"] is False
    assert outcome["phase2_exit_certified"] is False
    assert len(state["posts"]) == 1
    assert (
        provider_budget.get_summary(tenant_id=TENANT, workflow_id=run["id"])["outcome"]
        == outcome
    )
    response = _post(client, run["id"], message="Show provider costs")
    assert response.status_code == 200
    assert (
        "credit-only policy excludes external provider invoices"
        in response.json()["answer"]
    )
    budget = response.json()["snapshot"]["provider_usage"]["budget"]
    assert budget["declaration"]["budget_policy"] == "openrouter_credits_only"
    assert budget["outcome"]["external_provider_cost_covered"] is False


@credit_only
@pytest.mark.parametrize("kind", ["byok", "unknown_byok", "unknown_charge"])
def test_credit_only_does_not_turn_external_or_unknown_usage_into_evidence(
    budgeted_run, kind
):
    _, deps, run, _, _, state, _, execute = budgeted_run
    body = paid()
    if kind == "byok":
        body["usage"]["is_byok"] = True
    elif kind == "unknown_byok":
        body["usage"].pop("is_byok")
    else:
        body["usage"].pop("cost")
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        execute([body, paid(identity="must-not-dispatch")])
    assert len(state["posts"]) == 1
    terminal(deps, run)
    with pytest.raises(ValueError):
        provider_budget.seal_budget(
            tenant_id=TENANT,
            workflow_id=run["id"],
            snapshot=snapshot(usage=str(state["usage"]), include_byok_in_limit=False),
        )
    assert (
        not get_connection()
        .execute("SELECT 1 FROM provider_budget_outcomes")
        .fetchone()
    )


@credit_only
@pytest.mark.parametrize(
    "metadata",
    [
        {"byok_usage": "0.01"},
        {"limit": None, "limit_remaining": None},
        {"limit": "6", "limit_remaining": "6"},
        {"limit_reset": "daily"},
        {"usage": "0.1", "limit_remaining": "4.9"},
        {"is_management_key": True},
        {"expires_at": "2000-01-01T00:00:00Z"},
    ],
)
def test_credit_only_keeps_pre_dispatch_guards(budgeted_run, metadata):
    _, _, _, _, _, state, _, execute = budgeted_run
    state["metadata"] = {"include_byok_in_limit": False, **metadata}
    with pytest.raises((AgentRuntimeError, CapabilityExecutionError)):
        execute([paid()])
    assert not state["posts"]
    assert (
        not get_connection().execute("SELECT 1 FROM provider_budget_checks").fetchone()
    )


def test_policy_is_explicit_immutable_and_replays_in_its_original_mode(workspace_api):
    _, _, run, _ = supervised_run(workspace_api)
    evidence = snapshot(include_byok_in_limit=False)
    with pytest.raises(ValueError, match="excludes_byok"):
        provider_budget.declare_budget(
            tenant_id=TENANT, workflow_id=run["id"], ceiling="5", snapshot=evidence
        )
    declared = provider_budget.declare_budget(
        tenant_id=TENANT,
        workflow_id=run["id"],
        ceiling="5",
        snapshot=evidence,
        credit_only=True,
    )
    assert (
        provider_budget.declare_budget(
            tenant_id=TENANT,
            workflow_id=run["id"],
            ceiling="5",
            snapshot=evidence,
            credit_only=True,
        )
        == declared
    )
    with pytest.raises(ValueError, match="widened or rebound"):
        provider_budget.declare_budget(
            tenant_id=TENANT, workflow_id=run["id"], ceiling="5", snapshot=snapshot()
        )
    for invalid in (1, "true", None):
        with pytest.raises(ValueError, match="explicit"):
            provider_budget.declare_budget(
                tenant_id=TENANT,
                workflow_id=run["id"],
                ceiling="5",
                snapshot=evidence,
                credit_only=invalid,
            )


@pytest.mark.parametrize(
    "policy",
    [
        {
            "contract": "provider-budget-declaration.v1",
            "budget_policy": "openrouter_credits_only",
        },
        {"contract": "provider-budget-declaration.v2"},
        {
            "contract": "provider-budget-declaration.v2",
            "budget_policy": "all_provider_costs",
            "external_provider_cost_covered": False,
        },
        {
            "contract": "provider-budget-declaration.v2",
            "budget_policy": "openrouter_credits_only",
            "external_provider_cost_covered": 0,
        },
        {
            "contract": "provider-budget-declaration.v2",
            "budget_policy": "openrouter_credits_only",
            "external_provider_cost_covered": True,
        },
    ],
)
def test_policy_version_or_coverage_substitution_is_rejected(policy):
    with pytest.raises(ValueError):
        declaration_credit_only(policy)


def test_cli_requires_explicit_credit_only_and_preserves_provider_flag(
    monkeypatch, capsys
):
    monkeypatch.setattr(
        command, "read_key_budget", lambda key: snapshot(include_byok_in_limit=False)
    )
    monkeypatch.setattr(
        command, "set_database_path", lambda *a: pytest.fail("inspection touched DB")
    )
    assert command.main(["inspect", "--ceiling", "5"]) == 1
    assert (
        "provider_key_excludes_byok_from_limit"
        in json.loads(capsys.readouterr().out)["blockers"]
    )
    assert command.main(["inspect", "--ceiling", "5", "--credit-only"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["key_evidence"]["include_byok_in_limit"] is False
    assert result["external_provider_cost_covered"] is False
    assert result["budget_policy"] == "openrouter_credits_only"
    assert "external_byok_cost_is_unverified" in key_blockers(
        snapshot(byok_usage="0.01", include_byok_in_limit=False),
        ceiling="5",
        credit_only=True,
        now=datetime.now(timezone.utc),
    )
    for operation in ("seal", "show"):
        with pytest.raises(SystemExit):
            command.main([operation, "--credit-only"])

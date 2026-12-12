"""Outcome presentation is read-only, scoped and subordinate to completion proof."""

from copy import deepcopy
from types import SimpleNamespace
import json

import pytest

from api.runtime_composition import default_runtime
from application.services.conversation.workspace_outcome import read_workspace_outcome
from infrastructure.db.core.connection import get_connection
from tests.modules.test_operator_workspace import (
    workspace_api as workspace_api,
    experiment,
    prepare,
    confirm,
)
from tests.modules.test_operator_workspace_review import _approve_action
from tests.modules.test_operator_retry_integrity import validation_job
from tests.test_operator_conversation_api import TENANT, USER, _headers


def _snapshot():
    return {
        "scope": {"tenant_id": "tenant", "principal_id": "human:owner"},
        "run": {"id": "run", "status": "completed", "experiment_id": "experiment"},
        "authority_fence": "unchanged",
        "snapshot_digest": "digest",
        "fetched_at": "2026-12-12T12:00:00Z",
        "completion": {
            "state": "current",
            "projection": {"state": "current"},
            "authoritative_decision": {"status": "complete", "decision_id": "decision"},
        },
        "run_results": {"measurements": [], "validation_jobs": []},
        "actions": [{"status": "executed"}],
        "completeness": {"actions_complete": True},
        "provider_usage": {
            "state": "partial",
            "unit": "openrouter_credits",
            "observed_charge": "0",
            "total_request_count": 2,
            "included_request_count": 2,
            "included_reported_request_count": 1,
            "included_unreported_request_count": 1,
            "has_more": False,
        },
        "warnings": [],
    }


def _read(monkeypatch, first, second=None):
    snapshots = iter([first, deepcopy(first) if second is None else second])
    monkeypatch.setattr(
        "application.services.conversation.workspace_outcome.build_operator_snapshot",
        lambda **_: next(snapshots),
    )
    deps = SimpleNamespace(
        agent_actions=SimpleNamespace(
            list_agent_actions=lambda **_: [{"status": "executed"}]
        )
    )
    return read_workspace_outcome(
        deps=deps,
        completion_reader=None,
        tenant_id="tenant",
        principal_id="human:owner",
        run={"id": "run", "status": "completed"},
    )


@pytest.mark.parametrize(
    "fault", [None, "incomplete", "stale", "legacy", "missing", "failed"]
)
def test_lifecycle_and_labels_cannot_replace_completion_proof(monkeypatch, fault):
    snapshot = _snapshot()
    if fault == "incomplete":
        snapshot["completion"]["authoritative_decision"]["status"] = "incomplete"
    elif fault == "stale":
        snapshot["completion"]["projection"]["state"] = "stale"
    elif fault == "legacy":
        snapshot["completion"]["state"] = "legacy"
    elif fault == "missing":
        snapshot["completion"]["authoritative_decision"] = None
    elif fault == "failed":
        snapshot["run"]["status"] = "failed"
    result = _read(monkeypatch, snapshot)
    assert result["completion"]["verified"] is (fault is None)
    assert result["charges"]["observed_charge"] == "0"
    assert result["charges"]["included_unreported_request_count"] == 1
    assert (
        "missing comparison evidence" in result["next_decision"]
        if fault is None
        else "unverified completion" in result["next_decision"]
    )
    assert "merchant outcomes" in result["limitations"][0]


@pytest.mark.parametrize("fault", ["tenant", "principal", "run", "race", "integrity"])
def test_changed_or_substituted_snapshot_exposes_no_results_or_cost(monkeypatch, fault):
    original = _snapshot()
    fresh = deepcopy(original)
    if fault in {"tenant", "principal"}:
        fresh["scope"][fault + "_id"] = "another"
    elif fault == "run":
        fresh["run"]["id"] = "another"
    elif fault == "race":
        fresh["authority_fence"] = "new-result"
    else:
        fresh = None
    if fault == "integrity":

        def unavailable(**_):
            raise ValueError("private provider response / secret")

        monkeypatch.setattr(
            "application.services.conversation.workspace_outcome.build_operator_snapshot",
            unavailable,
        )
        deps = SimpleNamespace(
            agent_actions=SimpleNamespace(list_agent_actions=lambda **_: [])
        )
        result = read_workspace_outcome(
            deps=deps,
            completion_reader=None,
            tenant_id="tenant",
            principal_id="human:owner",
            run={"id": "run", "status": "completed"},
        )
    else:
        result = _read(monkeypatch, original, fresh)
    assert result["state"] == ("stale" if fault == "race" else "unavailable")
    assert set(result) == {"contract", "scope", "state"}


def test_unknown_charges_are_not_invented_or_replaced_with_zero(monkeypatch):
    snapshot = _snapshot()
    snapshot["provider_usage"] = {
        "state": "unavailable",
        "observed_charge": None,
        "secret": "never expose",
    }
    result = _read(monkeypatch, snapshot)
    assert result["charges"]["observed_charge"] is None
    assert "secret" not in json.dumps(result)


def _tables():
    conn = get_connection()
    return {
        r[0]: [
            tuple(x)
            for x in conn.execute('SELECT * FROM "' + r[0] + '" ORDER BY rowid')
        ]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name!='principals'"
        ).fetchall()
    }


def test_real_governed_history_handoff_keeps_exact_metrics_and_performs_no_work(
    workspace_api, monkeypatch
):
    client, deps = workspace_api
    exp = experiment(deps)
    control = deps.experiments.list_variants(experiment_id=exp["id"], client_id=TENANT)[
        0
    ]
    candidate = deps.experiments.add_variant(
        experiment_id=exp["id"],
        client_id=TENANT,
        label="Candidate",
        variant_type="copy",
        payload={"description": "qualified copy"},
    )
    created = confirm(client, prepare(client).json()).json()
    calls = []
    metrics = []

    def capability(**kwargs):
        name = kwargs["capability_name"]
        calls.append(name)
        if name in {"run_control_baseline", "run_variant"}:
            variant = control if name == "run_control_baseline" else candidate
            metric = deps.experiment_runs.create_metric(
                experiment_id=exp["id"],
                variant_id=variant["id"],
                metrics={
                    "wins": 0,
                    "total_runs": 3,
                    "win_rate": 0,
                    "avg_score": 0.2 if variant == control else 0.3,
                    "snapshot_version": 1,
                    "retrieval_fallback_runs": 0,
                },
            )
            metrics.append(metric)
            return {"metric_id": metric["id"], "variant_id": variant["id"]}
        if name == "request_synthetic_validation":
            action = deps.agent_actions.get_agent_action(
                action_id=kwargs["context"].agent_action_id
            )
            return {"validation_job_id": validation_job(deps, action)["id"]}
        return {
            "freeze_retrieval_protocol": {"snapshot_version": 1},
            "seed_hypotheses": {"hypothesis_ids": []},
            "generate_variants": {"created_variants": []},
            "review_validation_readiness": {
                "variant_id": candidate["id"],
                "readiness_state": "ready",
            },
            "update_posterior_and_decisions": {
                "variant_id": candidate["id"],
                "new_metric_id": "metric",
            },
            "recommend_next_action": {
                "recommendation": {
                    "action": "iterate_variant",
                    "confidence": 0.99,
                    "unsupported_claim": "guaranteed sales lift",
                }
            },
        }[name]

    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability", capability
    )
    for action in deps.agent_actions.list_agent_actions(agent_run_id=created["run_id"]):
        _approve_action(client, created, action)
        assert (
            default_runtime(deps)
            .step_once(run_id=created["run_id"], user_id=USER)
            .action["status"]
            == "executed"
        )
    assert (
        deps.agent_runs.get_agent_run(run_id=created["run_id"])["status"] == "completed"
    )
    unrelated = deps.experiment_runs.create_metric(
        experiment_id=exp["id"],
        variant_id=candidate["id"],
        metrics={"wins": 99, "total_runs": 99},
    )
    before = _tables()
    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability",
        lambda **_: pytest.fail("read repeated work"),
    )
    response = client.get(
        f"/conversation/operator/workspaces/{created['session_id']}",
        headers=_headers(),
        params={"client_id": TENANT},
    )
    assert response.status_code == 200, response.text
    outcome = response.json()["outcome"]
    assert outcome["completion"]["verified"] is True
    assert outcome["work"] == {"executed": 9, "included": 9, "has_more": False}
    assert {m["metric_id"] for m in outcome["measurements"]} == {
        m["id"] for m in metrics
    }
    assert unrelated["id"] not in json.dumps(outcome)
    assert "guaranteed sales lift" not in json.dumps(outcome)
    assert outcome["charges"]["observed_charge"] is None
    assert outcome["links"]["diagnostic"].endswith("#product-diagnostic")
    assert len(calls) == 9
    assert before == _tables()
    # Existing private-session guards apply before the outcome reader.
    deps.users.ensure_user("another-human")
    deps.clients.add_client_user(client_id=TENANT, user_id="another-human", role="analyst")
    denied = client.get(
        f"/conversation/operator/workspaces/{created['session_id']}",
        headers=_headers(principal_id="human:another-human"),
        params={"client_id": TENANT},
    )
    assert denied.status_code in {403, 404}
    assert "outcome" not in denied.json()

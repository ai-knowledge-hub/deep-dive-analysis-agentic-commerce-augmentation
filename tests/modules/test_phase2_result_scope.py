"""Default normalization, immutable plans, scoped results and restart continuity."""

import hashlib
import json

import pytest

from api.runtime_composition import default_runtime, default_completion_coordinator
from application.services.agent_runtime.worker import AgentRuntimeWorkerService
from infrastructure.db.core.connection import get_connection
from tests.modules.test_phase2_pilot_recovery import supervised_run, approve_first
from tests.modules.test_operator_workspace import workspace_api as workspace_api
from tests.test_operator_conversation_api import TENANT, _post


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _baseline(workspace_api, monkeypatch):
    client, deps, run, first = supervised_run(workspace_api)
    calls = []

    def provider(**kwargs):
        capability = kwargs["capability_name"]
        calls.append(capability)
        if capability == "freeze_retrieval_protocol":
            return {"snapshot_version": 1, "status": "frozen"}
        control = deps.experiments.list_variants(experiment_id=run["experiment_id"], client_id=TENANT)[0]
        metric = deps.experiment_runs.create_metric(experiment_id=run["experiment_id"], variant_id=control["id"],
            metrics={"wins": 0, "total_runs": 5, "win_rate": 0.0, "avg_score": 0.4014, "snapshot_version": 1, "retrieval_fallback_runs": 0})
        return {"metric_id": metric["id"], "experiment_id": run["experiment_id"], "variant_id": control["id"], "snapshot_version": 1, "status": "baseline_scored"}

    monkeypatch.setattr("application.services.agent_runtime.runtime.execute_capability", provider)
    approve_first(client, run, first)
    runtime = default_runtime(deps)
    runtime.step_once(run_id=run["id"], user_id="scheduler")
    baseline = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[1]
    assert "retrieval_max_results" not in baseline["inputs"]
    plan = tuple(get_connection().execute("SELECT input_json,input_hash FROM workflow_compatibility_tasks WHERE source_action_id=?", (baseline["id"],)).fetchone())
    approve_first(client, run, baseline)
    normalized = deps.agent_actions.get_agent_action(action_id=baseline["id"])
    assert normalized["inputs"]["retrieval_max_results"] == 5
    assert deps.workflow_compatibility.project_sequential_run(tenant_id=TENANT, run_id=run["id"])["outcome"] == "current"
    runtime.step_once(run_id=run["id"], user_id="scheduler")
    assert tuple(get_connection().execute("SELECT input_json,input_hash FROM workflow_compatibility_tasks WHERE source_action_id=?", (baseline["id"],)).fetchone()) == plan
    return client, deps, run, normalized, calls


def test_normalization_and_restart_keep_original_plan_and_two_effects(workspace_api, monkeypatch):
    _, deps, run, _, calls = _baseline(workspace_api, monkeypatch)
    conn = get_connection()
    before = {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in ["approval_effect_executions", "workflow_evidence_records", "workflow_task_results", "workflow_compatibility_tasks"]}
    database = conn.execute("PRAGMA database_list").fetchone()[2]
    deps.set_database_path(database)
    monkeypatch.setattr("application.services.agent_runtime.runtime.execute_capability", lambda **_: pytest.fail("completed action repeated"))
    summary = AgentRuntimeWorkerService(deps=deps, completion_coordinator=default_completion_coordinator(deps)).tick_client(client_id=TENANT, user_id="scheduler", max_steps_per_run=1)
    assert summary["steps_executed_total"] == 0
    assert not summary["results"][0]["last_error"]
    assert calls == ["freeze_retrieval_protocol", "run_control_baseline"]
    assert all(a["status"] == "proposed" for a in deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[2:])
    conn = get_connection()
    assert before == {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in before}
    deps.workflow_compatibility.project_sequential_run(tenant_id=TENANT, run_id=run["id"])
    p = deps.workflow_compatibility.get_sequential_projection(tenant_id=TENANT, run_id=run["id"])
    assert p["structure_and_event_ids_current"] is True
    assert p["governed_semantic_parity"] is True


@pytest.mark.parametrize("mutation", ["different_default", "different_experiment", "hash", "approval", "registry", "tool"])
def test_normalization_cannot_hide_real_plan_or_provenance_drift(workspace_api, monkeypatch, mutation):
    _, deps, run, action, _ = _baseline(workspace_api, monkeypatch)
    conn = get_connection()
    if mutation in {"different_default", "different_experiment", "hash"}:
        inputs = dict(action["inputs"])
        inputs["retrieval_max_results" if mutation != "different_experiment" else "experiment_id"] = 6 if mutation != "different_experiment" else "another-experiment"
        conn.execute("UPDATE agent_actions SET inputs_json=?,inputs_hash=? WHERE id=?", (json.dumps(inputs), _digest(inputs) if mutation != "hash" else "0" * 64, action["id"]))
    elif mutation == "approval":
        conn.execute("UPDATE agent_actions SET approval_id=NULL,approval_envelope_digest=NULL WHERE id=?", (action["id"],))
    elif mutation == "registry":
        conn.execute("UPDATE agent_runs SET registry_fingerprint=? WHERE id=?", ("0" * 64, run["id"]))
    else:
        conn.execute("UPDATE agent_actions SET tool_id='another.tool' WHERE id=?", (action["id"],))
    conn.commit()
    try:
        p = deps.workflow_compatibility.project_sequential_run(tenant_id=TENANT, run_id=run["id"])
    except ValueError:
        pass
    else:
        assert p["outcome"] != "current"


def test_chat_explains_only_linked_accepted_baseline_and_labels_validation_history(workspace_api, monkeypatch):
    client, deps, run, action, _ = _baseline(workspace_api, monkeypatch)
    # A newer metric for the SAME variant and unrelated validation must not win
    # over the accepted action's exact metric reference.
    control = deps.experiments.list_variants(experiment_id=run["experiment_id"], client_id=TENANT)[0]
    unrelated = deps.experiment_runs.create_metric(experiment_id=run["experiment_id"], variant_id=control["id"], metrics={"win_rate": 1.0, "total_runs": 99, "wins": 99})
    get_connection().execute("UPDATE experiment_metrics SET created_at='2030-01-01T00:00:00Z' WHERE id=?", (unrelated["id"],))
    get_connection().commit()
    deps.experiment_validations.create_validation(experiment_id=run["experiment_id"], variant_id=control["id"], client_id=TENANT, brand_id=None, product_id="product-1", platform="search", query_text="unrelated earlier observation", observed_products=["product-1"], observed_winner_variant_id=control["id"], observed_position=1, notes="history", is_correct=True)
    from dataclasses import replace
    from api.main import app
    from api.routes import operator_conversation
    selecting = replace(deps, generate=lambda _: '{"intent":"compare_baseline","fact_ids":[]}')
    app.dependency_overrides[operator_conversation._deps] = lambda: selecting
    app.dependency_overrides[operator_conversation._completion_coordinator] = lambda: default_completion_coordinator(selecting)
    response = _post(client, run["id"], message="Show baseline metrics and evidence")
    assert response.status_code == 200, response.text
    answer = response.json()["answer"]
    assert "0 wins across 5 queries" in answer
    assert "0.4014" in answer and "win rate 0%" in answer
    assert "pending; no accepted synthetic-validation result" in answer
    assert "Earlier experiment validation records do not verify this run" in answer
    assert "99" not in answer and "runtime-evidence:" not in answer

@pytest.mark.parametrize("mutation", ["none", "tenant", "workflow", "action", "receipt", "hash", "unaccepted", "stale", "variant"])
def test_readable_result_requires_current_accepted_exact_effect_scope(mutation):
    from application.services.conversation.run_results import build_run_results
    outputs = {"metric_id": "exact", "variant_id": "control"}
    action = {"id": "action", "status": "executed", "capability_name": "run_control_baseline", "outputs": outputs, "outputs_hash": _digest(outputs), "receipt_id": "receipt"}
    effect = {"tenant_id": "tenant", "workflow_id": "workflow", "action_id": "action", "status": "succeeded", "outputs_hash": _digest(outputs), "receipt_id": "receipt"}
    completion = {"projection": {"state": "current"}, "accepted_results": [{"task_id": "action", "validation_status": "accepted"}]}
    metric = {"id": "exact", "variant_id": "control", "metrics": {"win_rate": 0}}
    fields = {"tenant": "tenant_id", "workflow": "workflow_id", "action": "action_id", "receipt": "receipt_id", "hash": "outputs_hash"}
    if mutation in fields:
        effect[fields[mutation]] = "substituted"
    elif mutation == "unaccepted":
        completion["accepted_results"] = []
    elif mutation == "stale":
        completion["projection"]["state"] = "stale"
    elif mutation == "variant":
        metric["variant_id"] = "substituted"
    result = build_run_results(tenant_id="tenant", workflow_id="workflow", actions=[action], effects={"action": effect}, completion=completion, experiment={"metrics": [metric]}, validation_jobs=[])
    assert len(result["measurements"]) == (1 if mutation == "none" else 0)

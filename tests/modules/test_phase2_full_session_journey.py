"""Nine real capabilities, exact human reviews and synthetic external transport."""

from dataclasses import replace
from decimal import Decimal
import json
from types import SimpleNamespace

import pytest
import requests

from api.composition import default_deps
from api.main import app
from api.runtime_composition import default_completion_coordinator, default_worker
from infrastructure.db.core.connection import get_connection
import infrastructure.db.agent.provider_budget as provider_budget
from infrastructure.db.workflow.host_receipt_validation import validate_host_receipt
from infrastructure.llm.gateway import generate
from tests.modules.test_operator_workspace import workspace_api as workspace_api
from tests.modules.test_phase2_pilot_recovery import approve_first
from tests.modules import test_session_provider_connections as sessions
from tests.modules.test_session_provider_connections import (
    KEY,
    session_api as session_api,
    store as store,
)
from tests.modules.test_provider_budget_evidence import paid, snapshot
from tests.test_operator_conversation_api import TENANT


CAPABILITIES = (
    "freeze_retrieval_protocol",
    "run_control_baseline",
    "seed_hypotheses",
    "generate_variants",
    "run_variant",
    "request_synthetic_validation",
    "review_validation_readiness",
    "update_posterior_and_decisions",
    "recommend_next_action",
)


def response_for(prompt, deps, run):
    if "product gap research agent" in prompt:
        return json.dumps(
            {
                "products": [
                    {
                        "name": "Competing trainer",
                        "summary": "Running shoe for daily training",
                        "source_url": "https://example.com/trainer",
                    }
                ]
            }
        )
    if "You are scoring confidence for research notes." in prompt:
        return "0.8"
    if "senior experimentation strategist" in prompt:
        return json.dumps(
            {
                "candidates": [
                    {
                        "label": "Candidate",
                        "description": "Running shoe for daily training",
                        "rationale": "Clarify existing product context",
                        "confidence": 0.7,
                        "payload": {
                            "role": "candidate",
                            "source_type": "loop_evidence",
                            "evidence_basis": ["experiment"],
                        },
                    }
                ]
            }
        )
    if "Signal Extraction Skill" in prompt:
        return json.dumps(
            {
                "intent_signals": ["daily running"],
                "winner_signals": ["training"],
                "missing_signals": ["daily training context"],
            }
        )
    if "intent inference agent" in prompt:
        return json.dumps(
            {
                "primary_goal": "Find a running shoe for daily training",
                "confidence": 0.8,
            }
        )
    if "validation judge for commerce relevance" in prompt:
        candidate = next(
            v
            for v in deps.experiments.list_variants(experiment_id=run["experiment_id"])
            if (v.get("payload") or {}).get("role") == "candidate"
        )
        return json.dumps(
            {
                "winner_id": candidate["id"],
                "score": 0.8,
                "confidence": 0.8,
                "evidence_strength": "moderate",
                "rationale_bullets": ["Synthetic fixture judgment"],
                "flags": [],
            }
        )
    if "exactly one token: A, B, or TIE" in prompt:
        return "TIE"
    pytest.fail("Unmodeled external prompt: " + prompt[:150])


def verify_milestone(deps, action):
    conn = get_connection()
    outputs = action["outputs"]
    capability = action["capability_name"]
    if capability == "freeze_retrieval_protocol":
        snapshots = list(
            conn.execute("SELECT retrieval_json FROM experiment_retrieval_snapshots")
        )
        assert len(snapshots) == 5 and outputs["snapshot_version"] == 1
        assert all(
            json.loads(row[0])["candidates"][0]["url"] == "https://example.com/trainer"
            for row in snapshots
        )
    elif capability in {"run_control_baseline", "run_variant"}:
        assert outputs["total_runs"] == 5 and outputs["snapshot_version"] == 1
        metric = conn.execute(
            "SELECT variant_id FROM experiment_metrics WHERE id=?",
            (outputs["metric_id"],),
        ).fetchone()
        assert metric[0] == outputs["variant_id"]
        assert (
            conn.execute(
                "SELECT count(*) FROM experiment_runs WHERE variant_id=? AND snapshot_version=1",
                (outputs["variant_id"],),
            ).fetchone()[0]
            == 5
        )
    elif capability == "request_synthetic_validation":
        job = deps.validation_jobs.get_job(job_id=action["validation_job_id"])
        assert job["status"] == "completed" and job["agent_action_id"] == action["id"]
        assert job["requested_model"] == "provider/first"


@pytest.mark.parametrize("fault", ["none", "validation_transport", "validation_budget"])
def test_nine_real_capabilities_complete_under_individual_review_and_one_budget(
    session_api, monkeypatch, fault
):
    original = sessions.experiment

    def five_queries(deps):
        exp = original(deps)
        for n in range(4):
            deps.query_batteries.add_query(
                battery_id=exp["battery_id"],
                query_text=f"Running shoe for daily training {n}",
            )
        return exp

    monkeypatch.setattr(sessions, "experiment", five_queries)
    client, deps, connection, run, _ = sessions._new_session_run(session_api)
    # Restore the real application gateway; the workspace fixture's explanation
    # stub must not replace variant or signal generation during execution.
    deps = replace(deps, generate=generate)
    app.dependency_overrides[default_deps] = lambda: deps
    monkeypatch.setattr(
        "requests.sessions.Session.request",
        lambda *a, **kw: pytest.fail("Unexpected external network"),
    )
    # Embedding transport is external; use a fixed vector and retain the actual
    # alignment, ranking, gap, hypothesis, policy and belief implementations.
    monkeypatch.setattr(
        "shared.llm.embeddings._provider_singleton",
        SimpleNamespace(
            name="synthetic-local",
            dimension=2,
            embed=lambda _: [1.0, 0.5],
            embed_batch=lambda texts: [[1.0, 0.5] for _ in texts],
        ),
    )
    monkeypatch.setattr(
        "shared.llm.clients.openrouter.read_key_budget",
        lambda _: snapshot(
            usage=format(connection[2][0].normalize(), "f"),
            credential_fingerprint=sessions.FINGERPRINT,
            include_byok_in_limit=False,
        ),
    )
    calls = []

    def post(url, **kw):
        assert kw["headers"]["Authorization"] == "Bearer " + KEY
        assert kw["json"]["model"] == "provider/first"
        conn = get_connection()
        request = conn.execute(
            "SELECT * FROM provider_usage_requests ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
        assert request and not conn.in_transaction
        calls.append(request["call_id"])
        prompt = kw["json"]["messages"][-1]["content"]
        if (
            fault == "validation_transport"
            and "validation judge for commerce relevance" in prompt
        ):
            raise requests.Timeout("synthetic transport failure")
        connection[2][0] += Decimal("0.001")
        body = paid()
        body["id"] = f"gen-journey-{len(calls)}"
        body["model"] = "provider/first"
        body["usage"]["cost"] = "0.001"
        body["choices"][0]["message"]["content"] = response_for(prompt, deps, run)
        return SimpleNamespace(status_code=200, json=lambda **_: body)

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", post)
    actions = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])
    assert tuple(a["capability_name"] for a in actions) == CAPABILITIES
    completed = []
    for action in actions:
        assert (
            deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
            == "proposed"
        )
        before = len(calls)
        assert (
            default_worker(deps).tick_client(
                client_id=TENANT, user_id="scheduler", max_steps_per_run=1
            )["steps_executed_total"]
            == 0
        )
        assert len(calls) == before
        if (
            fault == "validation_budget"
            and action["capability_name"] == "request_synthetic_validation"
        ):
            connection[2][0] = Decimal("5")
        approve_first(client, run, action)
        payload = {"operation": "step", "run_id": run["id"], "action_id": action["id"]}
        body, headers = sessions.signed(payload)
        result = client.post("/provider-sessions", content=body, headers=headers)
        if (
            fault != "none"
            and action["capability_name"] == "request_synthetic_validation"
        ):
            assert result.status_code == 409, result.text
            recorded = deps.agent_actions.get_agent_action(action_id=action["id"])
            assert recorded["status"] == "failed"
            conn = get_connection()
            assert (
                conn.execute(
                    "SELECT count(*) FROM workflow_task_results WHERE validation_status='accepted'"
                ).fetchone()[0]
                == 5
            )
            assert (
                conn.execute(
                    "SELECT count(*) FROM experiment_retrieval_snapshots"
                ).fetchone()[0]
                == 5
            )
            assert (
                conn.execute(
                    "SELECT count(*) FROM approval_effect_executions WHERE status='uncertain'"
                ).fetchone()[0]
                == 1
            )
            assert not conn.execute(
                "SELECT 1 FROM experiment_recommendations"
            ).fetchone()
            assert not conn.execute("SELECT 1 FROM validation_results").fetchone()
            usage = deps.provider_usage.get_summary(
                tenant_id=TENANT, workflow_id=run["id"]
            )
            assert usage["included_unreported_request_count"] == int(
                fault == "validation_transport"
            )
            assert all(
                a["status"] == "proposed"
                for a in deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[
                    6:
                ]
            )
            assert len(calls) == before + int(fault == "validation_transport")
            no_more = len(calls)
            assert (
                client.post(
                    "/provider-sessions", content=body, headers=headers
                ).status_code
                == 409
            )
            assert len(calls) == no_more
            assert (
                deps.provider_usage.get_budget_declaration(
                    tenant_id=TENANT, workflow_id=run["id"]
                )["ceiling"]
                == "5"
            )
            assert (
                deps.agent_runs.get_agent_run(run_id=run["id"])["status"] != "completed"
            )
            return
        assert result.status_code == 200, (action["capability_name"], result.text)
        recorded = deps.agent_actions.get_agent_action(action_id=action["id"])
        assert recorded["status"] == "executed", recorded.get("error")
        verify_milestone(deps, recorded)
        if action["capability_name"] == "generate_variants":
            assert (
                recorded["outputs"]["requested_candidates"]
                == recorded["outputs"]["persisted_count"]
                == 1
            )
        completed.append(action["capability_name"])
        no_more = len(calls)
        assert (
            client.post("/provider-sessions", content=body, headers=headers).status_code
            == 409
        )
        assert len(calls) == no_more
    assert tuple(completed) == CAPABILITIES
    conn = get_connection()
    assert (
        conn.execute("SELECT count(*) FROM experiment_retrieval_snapshots").fetchone()[
            0
        ]
        == 5
    )
    assert (
        conn.execute(
            "SELECT count(*) FROM approval_effect_executions WHERE status='succeeded'"
        ).fetchone()[0]
        == 9
    )
    assert (
        conn.execute(
            "SELECT count(*) FROM workflow_task_results WHERE validation_status='accepted'"
        ).fetchone()[0]
        == 9
    )
    assert conn.execute("SELECT count(*) FROM validation_results").fetchone()[0] == 1
    assert (
        conn.execute("SELECT count(*) FROM experiment_recommendations").fetchone()[0]
        == 1
    )
    assert deps.agent_runs.get_agent_run(run_id=run["id"])["status"] == "completed"
    view = default_completion_coordinator(deps).get_completion_read_model(
        tenant_id=TENANT, workflow_id=run["id"]
    )
    assert view["authoritative_decision"]["status"] == "complete"
    usage = deps.provider_usage.get_summary(tenant_id=TENANT, workflow_id=run["id"])
    assert usage["included_unreported_request_count"] == 0
    assert usage["total_request_count"] == len(calls) == len(set(calls))
    assert (
        Decimal(usage["observed_charge"]) == Decimal(len(calls)) * Decimal("0.001") < 5
    )
    assert usage["budget"]["declaration"]["ceiling"] == "5"
    for row in conn.execute("SELECT * FROM approval_effect_executions"):
        effect = dict(row)
        if effect["receipt_id"].startswith("host-completion:"):
            validate_host_receipt(
                conn,
                effect=effect,
                snapshot=json.loads(effect["authorization_snapshot_json"]),
            )
    outcome = provider_budget.seal_budget(
        tenant_id=TENANT,
        workflow_id=run["id"],
        snapshot=snapshot(
            usage=format(connection[2][0].normalize(), "f"),
            credential_fingerprint=sessions.FINGERPRINT,
            include_byok_in_limit=False,
        ),
    )
    assert outcome["status"] == "recorded_within_declared_ceiling"
    assert (
        outcome["request_count"] == len(calls)
        and outcome["phase2_exit_certified"] is False
    )
    database = conn.execute("PRAGMA database_list").fetchone()[2]
    deps.set_database_path(database)
    restarted = default_completion_coordinator(deps).get_completion_read_model(
        tenant_id=TENANT, workflow_id=run["id"]
    )
    assert restarted["authoritative_decision"] == view["authoritative_decision"]

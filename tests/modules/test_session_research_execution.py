"""Real research/capability path with mocked transport, not a mocked capability."""

from decimal import Decimal
import json
from types import SimpleNamespace

import pytest

from infrastructure.db.core.connection import get_connection
from infrastructure.llm import research_agent
from tests.modules.test_operator_workspace import workspace_api as workspace_api
from tests.modules.test_phase2_pilot_recovery import approve_first
from tests.modules.test_session_provider_connections import (
    KEY,
    _new_session_run,
    session_api as session_api,
    signed,
    store as store,
)
from tests.modules.test_provider_budget_evidence import paid
from tests.test_operator_conversation_api import TENANT


@pytest.mark.parametrize("machine_provider", ["openrouter", "gemini", "gemini_cli"])
@pytest.mark.parametrize(
    "outcome", ["products", "unavailable", "revoked", "cap_reached"]
)
def test_session_research_freeze_preserves_budget_and_evidence_boundaries(
    session_api, monkeypatch, machine_provider, outcome
):
    client, deps, connection, run, _ = _new_session_run(session_api)
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    approve_first(client, run, action)
    # Research must agree with the gateway even when machine defaults differ.
    monkeypatch.setattr(
        research_agent,
        "settings",
        SimpleNamespace(
            llm_provider=machine_provider, openrouter_api_key=None, gemini_api_key=None
        ),
    )
    calls = []

    def post(url, **kw):
        assert kw["headers"]["Authorization"] == "Bearer " + KEY
        assert kw["json"]["model"] == "provider/first"
        calls.append(kw["json"]["model"])
        connection[2][0] += Decimal("0.125")
        body = paid()
        body["id"] = f"gen-research-{len(calls)}"
        body["choices"][0]["message"]["content"] = (
            json.dumps(
                {
                    "products": [
                        {
                            "name": "Running shoe",
                            "source_url": "https://example.com/shoe",
                            "summary": "Training shoe",
                        }
                    ]
                }
            )
            if len(calls) == 1 and outcome != "unavailable"
            else "0.8"
        )
        if outcome == "revoked":
            connection[1][0] += 121
        if outcome == "cap_reached":
            connection[2][0] = Decimal("5")
        return SimpleNamespace(status_code=200, json=lambda **_: body)

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", post)
    payload = {"operation": "step", "run_id": run["id"], "action_id": action["id"]}
    body, headers = signed(payload)
    response = client.post("/provider-sessions", content=body, headers=headers)
    conn = get_connection()
    snapshots = list(conn.execute("SELECT * FROM experiment_retrieval_snapshots"))
    recorded = deps.agent_actions.get_agent_action(action_id=action["id"])
    if outcome == "products":
        assert response.status_code == 200, response.text
        assert len(snapshots) == 1 and recorded["status"] == "executed"
        retrieval = json.loads(snapshots[0]["retrieval_json"])
        assert retrieval["candidates"][0]["url"] == "https://example.com/shoe"
    elif outcome == "unavailable":
        assert recorded["status"] != "executed"
        assert not snapshots
        assert not conn.execute("SELECT 1 FROM workflow_task_results").fetchone()
        experiment = deps.experiments.get_experiment(
            experiment_id=run["experiment_id"], client_id=TENANT
        )
        assert experiment["protocol_snapshot_version"] == 0
    # Confidence generation is also session-bound. A lost lease/cap between
    # calls can never switch to an ambient credential or spend again.
    assert len(calls) == (1 if outcome in {"revoked", "cap_reached"} else 2)
    assert len(list(conn.execute("SELECT * FROM provider_usage_requests"))) == len(
        calls
    )
    assert (
        deps.provider_usage.get_budget_declaration(
            tenant_id=TENANT, workflow_id=run["id"]
        )["ceiling"]
        == "5"
    )
    assert (
        client.post("/provider-sessions", content=body, headers=headers).status_code
        == 409
    )
    assert len(calls) <= 2
    for table in ("experiment_retrieval_snapshots", "replay_records", "agent_actions"):
        assert KEY not in json.dumps(
            [tuple(r) for r in conn.execute(f"SELECT * FROM {table}")]
        )

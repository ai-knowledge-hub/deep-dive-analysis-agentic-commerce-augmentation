"""Counter freshness cannot become another paid attempt or hide research failure."""

from decimal import Decimal
import json
from types import SimpleNamespace

import pytest

from infrastructure.db.core.connection import get_connection
from tests.modules.test_operator_workspace import workspace_api as workspace_api
from tests.modules.test_phase2_pilot_recovery import approve_first
from tests.modules import test_session_provider_connections as sessions
from tests.modules.test_session_provider_connections import (
    KEY,
    FINGERPRINT,
    session_api as session_api,
    store as store,
)
from tests.modules.test_provider_budget_evidence import paid, snapshot
from tests.test_operator_conversation_api import TENANT


def setup_research(session_api, monkeypatch, counter):
    original = sessions.experiment

    def two_queries(deps):
        exp = original(deps)
        deps.query_batteries.add_query(
            battery_id=exp["battery_id"], query_text="Second shopping query"
        )
        return exp

    monkeypatch.setattr(sessions, "experiment", two_queries)
    client, deps, connection, run, _ = sessions._new_session_run(session_api)
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    approve_first(client, run, action)
    state = {"posts": 0, "metadata_reads": 0, "reads_after_post": 0}

    def metadata(key):
        assert key == KEY
        state["metadata_reads"] += 1
        state["reads_after_post"] += 1
        actual = connection[2][0]
        observed = counter(state, actual)
        return snapshot(
            usage=format(observed.normalize(), "f"),
            credential_fingerprint=FINGERPRINT,
            include_byok_in_limit=False,
        )

    def post(url, **kw):
        assert kw["headers"]["Authorization"] == "Bearer " + KEY
        state["posts"] += 1
        state["reads_after_post"] = 0
        connection[2][0] += Decimal("0.125")
        body = paid()
        body["id"] = f"gen-lag-{state['posts']}"
        body["choices"][0]["message"]["content"] = (
            json.dumps(
                {
                    "products": [
                        {
                            "name": "Training shoe",
                            "summary": "Road shoe",
                            "source_url": "https://example.com/shoe",
                        }
                    ]
                }
            )
            if "product gap research agent" in kw["json"]["messages"][-1]["content"]
            else "0.8"
        )
        return SimpleNamespace(status_code=200, json=lambda **_: body)

    monkeypatch.setattr("shared.llm.clients.openrouter.read_key_budget", metadata)
    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", post)
    return client, deps, run, action, state


def step(client, run, action):
    body, headers = sessions.signed(
        {"operation": "step", "run_id": run["id"], "action_id": action["id"]}
    )
    return client.post("/provider-sessions", content=body, headers=headers)


def test_counter_catches_up_before_dispatch_without_repeating_paid_calls(
    session_api, monkeypatch
):
    def delayed(state, actual):
        return (
            max(Decimal(0), actual - Decimal("0.125"))
            if state["reads_after_post"] <= 2
            else actual
        )

    client, deps, run, action, state = setup_research(session_api, monkeypatch, delayed)
    response = step(client, run, action)
    assert response.status_code == 200, (response.text, state)
    assert state["posts"] == 4
    assert state["metadata_reads"] == 10
    conn = get_connection()
    assert (
        conn.execute("SELECT count(*) FROM experiment_retrieval_snapshots").fetchone()[
            0
        ]
        == 2
    )
    assert (
        conn.execute("SELECT count(*) FROM provider_usage_requests").fetchone()[0] == 4
    )
    assert (
        conn.execute("SELECT count(*) FROM provider_budget_checks").fetchone()[0] == 4
    )
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "executed"
    )
    assert Decimal(
        deps.provider_usage.get_summary(tenant_id=TENANT, workflow_id=run["id"])[
            "observed_charge"
        ]
    ) == Decimal("0.5")


@pytest.mark.parametrize(
    "counter_mode,code",
    [
        ("behind", "provider_counter_pending"),
        ("ahead", "provider_counter_mismatch"),
    ],
)
def test_unreconciled_counters_stop_with_a_retained_safe_cause(
    session_api, monkeypatch, counter_mode, code
):
    def counter(state, actual):
        if not state["posts"]:
            return actual
        return Decimal(0) if counter_mode == "behind" else actual + Decimal("0.01")

    client, deps, run, action, state = setup_research(session_api, monkeypatch, counter)
    response = step(client, run, action)
    if counter_mode == "behind":
        assert response.status_code == 200 and response.json()["status"] == "paused"
        assert "Paid responses are checkpointed" in response.text
        assert "Research failed" not in response.text
        effect = (
            get_connection()
            .execute("SELECT status,error_code FROM approval_effect_executions")
            .fetchone()
        )
        assert tuple(effect) == ("started", None)
        assert (
            get_connection()
            .execute("SELECT count(*) FROM provider_response_checkpoints")
            .fetchone()[0]
            == 1
        )
        assert (
            get_connection()
            .execute("SELECT count(*) FROM provider_checkpoint_waits")
            .fetchone()[0]
            == 1
        )
    else:
        assert response.status_code == 409
        assert code in response.text
    assert state["posts"] == 1
    conn = get_connection()
    assert not conn.execute("SELECT 1 FROM experiment_retrieval_snapshots").fetchone()
    assert not conn.execute("SELECT 1 FROM workflow_task_results").fetchone()
    records = [
        json.loads(row[0])
        for row in conn.execute(
            "SELECT record_json FROM replay_records WHERE run_type='conversation.research'"
        )
    ]
    if counter_mode == "behind":
        assert not records  # Incomplete research is not a completed replay result.
    else:
        assert any(
            (r["outputs"].get("research_failure") or {}).get("code") == code
            for r in records
        )
    assert KEY not in response.text and KEY not in json.dumps(records)
    assert (
        deps.provider_usage.get_budget_declaration(
            tenant_id=TENANT, workflow_id=run["id"]
        )["ceiling"]
        == "5"
    )

"""Real governed handler with synthetic transport: context, cost and replay invariants."""

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from infrastructure.db.core.connection import get_connection
from domain.commerce.research_context import (
    LEGACY_RESEARCH_CONTEXT,
    product_research_context,
)
from tests.modules.test_operator_workspace import workspace_api as workspace_api
from tests.modules.test_session_provider_connections import (
    session_api as session_api,
    store as store,
    _new_session_run,
)
from tests.modules.test_provider_checkpoint_recovery import (
    pending as checkpoint_pending,
    operation,
)
from tests.modules.test_phase2_pilot_recovery import approve_first
from tests.modules.test_provider_budget_evidence import paid
from scripts.seed.seed_tv_diagnostic import TASKS, SKU


def test_three_buyer_tasks_receive_the_exact_product_without_inventing_constraints(
    session_api, monkeypatch
):
    client, deps, connection, run, _ = _new_session_run(session_api)
    conn = get_connection()
    conn.execute(
        "UPDATE products SET name='Samsung S95F 55-inch',description='Delivery destination and deadline are unknown.',metadata_json=?",
        (json.dumps({"sku": SKU, "internal_secret": "never-send-this"}),),
    )
    conn.execute("UPDATE query_battery_queries SET query_text=?", (TASKS[0],))
    conn.commit()
    battery = deps.experiments.get_experiment(
        run["experiment_id"], client_id=run["client_id"]
    )["battery_id"]
    for task in TASKS[1:]:
        deps.query_batteries.add_query(battery_id=battery, query_text=task)
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    approve_first(client, run, action)
    requests = []

    def post(*args, **kwargs):
        prompt = kwargs["json"]["messages"][-1]["content"]
        requests.append(prompt)
        connection[2][0] += Decimal("0.001")
        content = (
            json.dumps(
                {
                    "products": [
                        {
                            "name": "Samsung S95F 55-inch",
                            "source_url": "https://example.com/tv",
                            "summary": "Supplied fixture: delivery and collection costs unknown.",
                        }
                    ]
                }
            )
            if len(requests) % 2
            else "0.3"
        )
        data = paid(charge="0.001", identity=f"context-{len(requests)}")
        data["choices"][0]["message"]["content"] = content
        return SimpleNamespace(status_code=200, json=lambda **_: data)

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", post)
    response = operation(client, run, action)
    assert response.status_code == 200, response.text
    assert len(requests) == 6
    for task, prompt in zip(TASKS, requests[::2]):
        assert task in prompt and SKU in prompt and "Samsung S95F" in prompt
        assert (
            "Keep missing seller, stock, delivery destination/deadline, and return charges unknown"
            in prompt
        )
        assert "never-send-this" not in prompt
    assert (
        conn.execute("SELECT count(*) FROM experiment_retrieval_snapshots").fetchone()[
            0
        ]
        == 3
    )
    assert (
        conn.execute("SELECT protocol_snapshot_version FROM experiments").fetchone()[0]
        == 1
    )


def test_empty_primary_result_does_not_buy_an_optional_confidence_call(
    session_api, monkeypatch
):
    client, deps, connection, run, _ = _new_session_run(session_api)
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    approve_first(client, run, action)
    calls = []

    def post(*args, **kwargs):
        calls.append(kwargs)
        connection[2][0] += Decimal("0.001")
        data = paid(charge="0.001", identity="empty-product-result")
        data["choices"][0]["message"]["content"] = (
            '{"products":[],"notes":["Destination and deadline were not supplied."]}'
        )
        return SimpleNamespace(status_code=200, json=lambda **_: data)

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", post)
    assert operation(client, run, action).status_code == 409
    assert len(calls) == 1
    conn = get_connection()
    assert (
        conn.execute("SELECT count(*) FROM provider_response_checkpoints").fetchone()[0]
        == 1
    )
    assert not conn.execute("SELECT 1 FROM experiment_retrieval_snapshots").fetchone()
    view = operation(client, run, action, "checkpoint").json()
    assert view["available"] is False and view["saved_responses"] == 1
    assert "retained for inspection" in view["reason"]


def test_legacy_checkpoint_keeps_its_original_prompt_and_paid_identity(
    session_api, monkeypatch, request
):
    import infrastructure.db.agent.provider_usage as usage

    with monkeypatch.context() as old:
        old.setattr(usage, "checkpoint_context_version", lambda **_: 1)
        result = checkpoint_pending.__wrapped__(session_api, monkeypatch, request)
    client, deps, connection, run, action, calls, state = result
    assert LEGACY_RESEARCH_CONTEXT in calls[0]["messages"][-1]["content"]
    original = dict(
        get_connection().execute("SELECT * FROM provider_usage_requests").fetchone()
    )
    connection[2][0] = Decimal("0.001")
    response = operation(
        client, run, action, "continue", checkpoint_digest=state["checkpoint_digest"]
    )
    assert response.status_code == 200, response.text
    assert len(calls) == 2
    assert (
        dict(
            get_connection()
            .execute(
                "SELECT * FROM provider_usage_requests WHERE call_id=?",
                (original["call_id"],),
            )
            .fetchone()
        )
        == original
    )


@pytest.mark.parametrize(
    "when", ["before_open", "before_next_request", "before_commit"]
)
def test_product_context_drift_never_commits_or_dispatches_against_old_context(
    session_api, monkeypatch, when
):
    client, deps, connection, run, _ = _new_session_run(session_api)
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    approve_first(client, run, action)
    calls = []

    def change():
        conn = get_connection()
        conn.execute("UPDATE products SET name='Changed product after context capture'")
        conn.commit()

    if when == "before_open":
        from application.services.experiment.runner import ExperimentRunner

        research = ExperimentRunner._safe_run_research

        def mutate_research(self, **kwargs):
            change()
            return research(self, **kwargs)

        monkeypatch.setattr(ExperimentRunner, "_safe_run_research", mutate_research)
    if when == "before_commit":
        commit = deps.experiment_retrieval_snapshots.commit_protocol

        def mutate_commit(**kwargs):
            change()
            return commit(**kwargs)

        monkeypatch.setattr(
            deps.experiment_retrieval_snapshots, "commit_protocol", mutate_commit
        )

    def post(*args, **kwargs):
        calls.append(kwargs)
        connection[2][0] += Decimal("0.001")
        if when == "before_next_request":
            change()
        data = paid(charge="0.001", identity=f"drift-{len(calls)}")
        data["choices"][0]["message"]["content"] = (
            '{"products":[{"name":"Shoe","source_url":"https://example.com/shoe","summary":"Fixture"}]}'
            if len(calls) == 1
            else "0.3"
        )
        return SimpleNamespace(status_code=200, json=lambda **_: data)

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", post)
    assert operation(client, run, action).status_code == 409
    assert (
        len(calls)
        == {"before_open": 0, "before_next_request": 1, "before_commit": 2}[when]
    )
    conn = get_connection()
    assert not conn.execute("SELECT 1 FROM experiment_retrieval_snapshots").fetchone()
    assert (
        conn.execute("SELECT protocol_snapshot_version FROM experiments").fetchone()[0]
        == 0
    )


def test_context_is_bounded_and_excludes_arbitrary_metadata():
    context = product_research_context(
        {
            "name": "TV",
            "description": "Known information",
            "metadata": {"sku": SKU, "secret": "private", "another_tenant": "other"},
        }
    )
    assert (
        SKU in context and "private" not in context and "another_tenant" not in context
    )
    assert len(context) <= 2200
    with pytest.raises(ValueError, match="bounded context"):
        product_research_context({"name": "x" * 2000})


def test_internal_catalog_notes_do_not_invalidate_the_paid_context(checkpoint_pending):
    client, deps, connection, run, action, calls, state = checkpoint_pending
    conn = get_connection()
    conn.execute(
        "UPDATE products SET metadata_json=json_set(coalesce(metadata_json,'{}'),'$.internal_note','Unrelated bookkeeping')"
    )
    conn.commit()
    connection[2][0] = Decimal("0.001")
    response = operation(
        client, run, action, "continue", checkpoint_digest=state["checkpoint_digest"]
    )
    assert response.status_code == 200, response.text
    assert len(calls) == 2
    assert (
        conn.execute("SELECT count(*) FROM provider_usage_requests").fetchone()[0] == 2
    )

"""Unavailable research must not become frozen or reusable experiment evidence."""

from copy import deepcopy
from dataclasses import replace
import json

import pytest

from application.services.experiment.retrieval_evidence import (
    _extract_retrieval_candidates,
    require_retrieval_evidence,
)
from application.services.experiment.runner import ExperimentRunner
from infrastructure.db.core.connection import get_connection
from tests.modules.test_operator_workspace import (
    workspace_api as workspace_api,
    experiment,
)
from tests.test_operator_conversation_api import TENANT


PRODUCT = {
    "title": "Training shoe",
    "summary": "Road running shoe",
    "url": "https://example.com/shoe",
    "source": "research",
}


@pytest.mark.parametrize(
    "change",
    [
        {"url": None},
        {"url": "javascript:alert(1)"},
        {"url": "https://"},
        {"url": "file:///tmp/shoe"},
        {"url": "https://user:password@example.com/shoe"},
        {"source": "fallback"},
        {"title": "Research summary unavailable"},
        {"summary": "Research unavailable: provider request failed"},
    ],
)
def test_unavailable_or_unsourced_insights_are_not_candidates(change):
    research = {"insights": [{**PRODUCT, **change}]}
    assert _extract_retrieval_candidates(research=research, limit=5) == []


def test_error_responses_and_failed_tool_results_cannot_supply_candidates():
    payload = {
        "model_response": {"error": "offline"},
        "insights": [PRODUCT],
        "tool_outputs": [
            {
                "name": "product_search",
                "output": {
                    "error": "incomplete",
                    "results": [{"name": "shoe", "url": "https://example.com/shoe"}],
                },
            }
        ],
    }
    assert _extract_retrieval_candidates(research=payload, limit=5) == []
    payload["tool_outputs"][0]["output"].pop("error")
    candidates = _extract_retrieval_candidates(research=payload, limit=5)
    assert len(candidates) == 1 and candidates[0]["name"] == "shoe"


@pytest.mark.parametrize(
    "change",
    [
        {"candidate_count": 0},
        {"candidate_count": True},
        {"candidates": []},
        {"candidates": [None]},
        {"candidates": [{"name": "Research summary unavailable", "url": None}]},
        {
            "candidates": [
                {
                    "name": "shoe",
                    "url": "https://example.com/shoe",
                    "metadata": {"retrieval_source": "fallback"},
                }
            ]
        },
    ],
)
def test_persisted_payload_cannot_mask_invalid_candidates(change):
    payload = {
        "candidate_count": 1,
        "candidates": [{"name": "shoe", "url": "https://example.com/shoe"}],
    }
    with pytest.raises(ValueError, match="Retrieval evidence unavailable or invalid"):
        require_retrieval_evidence({**payload, **change})


@pytest.mark.parametrize("failure", ["empty", "fallback", "exception"])
def test_late_query_failure_does_not_write_partial_snapshots(workspace_api, failure):
    _, deps = workspace_api
    exp = experiment(deps)
    deps.query_batteries.add_query(battery_id=exp["battery_id"], query_text="second")
    calls = []

    def research(**_):
        calls.append(1)
        if len(calls) == 1:
            return {"insights": [PRODUCT]}
        if failure == "exception":
            raise RuntimeError("provider unavailable")
        return (
            {}
            if failure == "empty"
            else {
                "insights": [
                    {"title": "Research summary unavailable", "source": "fallback"}
                ]
            }
        )

    runner = ExperimentRunner(deps=replace(deps, run_research=research))
    before = deps.experiments.get_experiment(experiment_id=exp["id"], client_id=TENANT)
    error = (
        "research_dependency_failed"
        if failure == "exception"
        else "Retrieval evidence unavailable or invalid"
    )
    with pytest.raises(ValueError, match=error):
        runner.freeze_retrieval_protocol(experiment_id=exp["id"], client_id=TENANT)
    assert calls == [1, 1]
    assert not deps.experiment_retrieval_snapshots.list_snapshots(
        experiment_id=exp["id"]
    )
    assert (
        deps.experiments.get_experiment(experiment_id=exp["id"], client_id=TENANT)
        == before
    )


@pytest.mark.parametrize("entry", ["freeze", "baseline"])
@pytest.mark.parametrize("corruption", ["fallback", "missing", "mixed"])
def test_invalid_frozen_history_blocks_reuse_without_research_or_mutation(
    workspace_api, entry, corruption
):
    _, deps = workspace_api
    exp = experiment(deps)
    deps.query_batteries.add_query(battery_id=exp["battery_id"], query_text="second")
    runner = ExperimentRunner(
        deps=replace(deps, run_research=lambda **_: {"insights": [PRODUCT]})
    )
    assert (
        runner.freeze_retrieval_protocol(experiment_id=exp["id"], client_id=TENANT)[
            "snapshot_version"
        ]
        == 1
    )
    conn = get_connection()
    rows = list(
        conn.execute("SELECT * FROM experiment_retrieval_snapshots ORDER BY id")
    )
    if corruption == "missing":
        conn.execute(
            "DELETE FROM experiment_retrieval_snapshots WHERE id=?", (rows[0]["id"],)
        )
    else:
        payload = json.loads(rows[0]["retrieval_json"])
        bad = {
            "name": "Research summary unavailable",
            "description": "Research unavailable",
            "source": "retrieval",
            "url": None,
            "metadata": {"retrieval_source": "fallback"},
        }
        payload["candidates"] = (
            [bad] if corruption == "fallback" else payload["candidates"] + [bad]
        )
        payload["candidate_count"] = len(payload["candidates"])
        conn.execute(
            "UPDATE experiment_retrieval_snapshots SET retrieval_json=? WHERE id=?",
            (json.dumps(payload), rows[0]["id"]),
        )
    conn.commit()
    snapshots = [
        tuple(r) for r in conn.execute("SELECT * FROM experiment_retrieval_snapshots")
    ]
    before = deps.experiments.get_experiment(experiment_id=exp["id"], client_id=TENANT)

    def no_research(**_):
        pytest.fail("Frozen history triggered unapproved research")

    runner = ExperimentRunner(deps=replace(deps, run_research=no_research))
    with pytest.raises(ValueError, match="[Rr]etrieval evidence"):
        if entry == "freeze":
            runner.freeze_retrieval_protocol(experiment_id=exp["id"], client_id=TENANT)
        else:
            control = deps.experiments.list_variants(experiment_id=exp["id"])[0]
            runner.run_experiment(
                experiment_id=exp["id"],
                variant_id=control["id"],
                client_id=TENANT,
                execution_mode="retrieval_backed",
            )
    assert [
        tuple(r) for r in conn.execute("SELECT * FROM experiment_retrieval_snapshots")
    ] == snapshots
    assert (
        deps.experiments.get_experiment(experiment_id=exp["id"], client_id=TENANT)
        == before
    )
    assert not conn.execute("SELECT 1 FROM experiment_runs").fetchone()


def test_valid_frozen_evidence_replays_without_new_research(workspace_api):
    _, deps = workspace_api
    exp = experiment(deps)
    calls = []

    def research(**_):
        calls.append(1)
        return {"insights": [deepcopy(PRODUCT)]}

    runner = ExperimentRunner(deps=replace(deps, run_research=research))
    first = runner.freeze_retrieval_protocol(experiment_id=exp["id"], client_id=TENANT)
    assert (
        runner.freeze_retrieval_protocol(experiment_id=exp["id"], client_id=TENANT)
        == first
    )
    assert calls == [1]

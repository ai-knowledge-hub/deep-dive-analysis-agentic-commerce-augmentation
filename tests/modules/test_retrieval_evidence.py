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


def test_experiment_refresh_reuses_observation_but_new_batch_is_distinct(
    workspace_api, monkeypatch
):
    _, deps = workspace_api
    exp = experiment(deps)
    control = deps.experiments.list_variants(experiment_id=exp["id"])[0]
    candidate = deps.experiments.add_variant(
        experiment_id=exp["id"],
        client_id=TENANT,
        label="Candidate",
        variant_type="copy",
        payload={"role": "candidate", "copy": "Clear description"},
    )
    runner = ExperimentRunner(
        deps=replace(deps, run_research=lambda **_: {"insights": [PRODUCT]})
    )
    runner.freeze_retrieval_protocol(experiment_id=exp["id"], client_id=TENANT)
    deps.experiment_runs.create_metric(
        experiment_id=exp["id"],
        variant_id=control["id"],
        metrics={
            "execution_mode": "retrieval_backed",
            "snapshot_version": 1,
            "win_rate": 0.5,
        },
    )
    # Replace external simulation/judge calls, retain persisted run identities,
    # aggregation, metric selection, belief writes and decision refresh.
    monkeypatch.setattr(
        runner,
        "_run_query_with_mode",
        lambda **_: (
            {
                "run_id": None,
                "result": {
                    "winner_id": "product-1",
                    "scores": [
                        {"product_id": "product-1", "score": 0.8},
                        {"product_id": "other", "score": 0.6},
                    ],
                },
            },
            "retrieval_backed",
            {},
        ),
    )
    monkeypatch.setattr(
        "application.services.experiment.runner._run_pairwise_judges",
        lambda **_: ([], None),
    )
    args = {
        "experiment_id": exp["id"],
        "variant_id": candidate["id"],
        "client_id": TENANT,
    }
    first = runner.run_experiment(**args, execution_mode="retrieval_backed").metrics
    for _ in range(2):
        runner.update_posterior_and_decisions(**args)
        refreshed = deps.experiment_runs.list_metrics(
            experiment_id=exp["id"], variant_id=candidate["id"], limit=1
        )[0]["metrics"]
        assert refreshed["belief_observation_id"] == first["belief_observation_id"]
        assert refreshed["belief_revision_id"] == first["belief_revision_id"]
        assert refreshed["posterior"] == first["posterior"]
    assert (
        get_connection().execute("SELECT count(*) FROM belief_revisions").fetchone()[0]
        == 1
    )
    second = runner.run_experiment(**args, execution_mode="retrieval_backed").metrics
    assert second["belief_observation_id"] != first["belief_observation_id"]
    assert second["belief_revision_id"] != first["belief_revision_id"]
    assert (
        get_connection().execute("SELECT count(*) FROM belief_revisions").fetchone()[0]
        == 2
    )
    runner.update_posterior_and_decisions(**args)
    latest = deps.experiment_runs.list_metrics(
        experiment_id=exp["id"], variant_id=candidate["id"], limit=1
    )[0]["metrics"]
    assert latest["belief_revision_id"] == second["belief_revision_id"]

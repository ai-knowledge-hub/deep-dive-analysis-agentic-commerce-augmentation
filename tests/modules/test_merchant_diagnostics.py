"""Scenario coverage, authority, source bounds and append-only capture contracts."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import sqlite3
from threading import Barrier

import pytest

from api.composition import default_deps
from application.services.diagnostics.service import DiagnosticService
from domain.diagnostics.models import DiagnosticConflict
from shared.db.connection import get_connection, init_db, set_database_path

NOW = datetime.now(timezone.utc)
ACTOR = "human:reviewer"
# Pin the five-stage product contract independently of the production constants.
STAGES = (
    "access",
    "representation",
    "constraint_fit",
    "offer_verification",
    "next_step",
)


@pytest.fixture
def diagnostic(tmp_path):
    set_database_path(tmp_path / "diagnostic.db")
    init_db()
    deps = default_deps()
    for tenant in ("a", "b"):
        deps.clients.create_client(client_id=tenant, name=tenant)
        deps.clients.create_brand(
            brand_id="brand-" + tenant, client_id=tenant, name=tenant
        )
        deps.clients.create_product(
            product_id="product-" + tenant,
            brand_id="brand-" + tenant,
            name="TV",
            metadata={"sku": "TV"},
        )
    exp = deps.experiments.create_experiment(
        client_id="a", brand_id="brand-a", product_id="product-a", name="Diagnostic"
    )
    variants = [
        deps.experiments.add_variant(
            experiment_id=exp["id"],
            client_id="a",
            label=role,
            variant_type="copy",
            payload={"role": role, "copy": role},
        )
        for role in ("control", "candidate")
    ]
    definition = {
        "product_sku": "TV",
        "market": "GB",
        "control_variant_id": variants[0]["id"],
        "candidate_variant_id": variants[1]["id"],
        "proposed_repair": "Clarify existing glare evidence",
        "evaluator_version": "review.v1",
        "scenarios": [
            {
                "id": "glare",
                "version": "1",
                "buyer_task": "Find a TV for a bright room",
                "criteria": {s: "Verify " + s for s in STAGES},
            }
        ],
        "sources": [
            {
                "id": "p",
                "url": "https://example.com/tv",
                "source_class": "manufacturer_claim",
                "excerpt": "Qualified manufacturer glare claim",
                "captured_at": (NOW - timedelta(hours=1)).isoformat(),
                "valid_until": (NOW + timedelta(hours=2)).isoformat(),
            }
        ],
    }
    return DiagnosticService(deps=deps), deps, exp, variants, definition


def freeze(data, **changes):
    service, _, exp, _, definition = data
    return service.freeze(
        client_id="a",
        experiment_id=exp["id"],
        actor_id=ACTOR,
        authorize=lambda: ACTOR,
        definition={**deepcopy(definition), **changes},
    )


def observation(data, index=0, **changes):
    if not hasattr(data[0], "_test_observed_at"):
        data[0]._test_observed_at = datetime.now(timezone.utc).isoformat()
    return {
        "scenario_id": "glare",
        "variant_id": data[3][index]["id"],
        "pair_id": "trial-1",
        "occurred_at": data[0]._test_observed_at,
        "conditions": {
            "mode": "internal_simulation",
            "capture": "operator_capture",
            "surface": "offline fixture",
            "buyer_context": "UK bright room",
            "tools": [],
            "budget": "No paid calls",
        },
        "attempt_status": "completed",
        "response": "Authored response",
        "findings": {
            s: {
                "status": "supported",
                "reason": "Operator assessment of " + s,
                "source_ids": ["p"],
            }
            for s in STAGES
        },
        **changes,
    }


def record(data, protocol, value):
    return data[0].observe(
        client_id="a",
        experiment_id=data[2]["id"],
        protocol_id=protocol["id"],
        observation=value,
        actor_id=ACTOR,
        authorize=lambda: ACTOR,
    )


def report(data, protocol, **kwargs):
    return data[0].report(
        client_id="a",
        experiment_id=data[2]["id"],
        protocol_id=protocol["id"],
        authorize=lambda: ACTOR,
        as_of=kwargs.pop("as_of", datetime.now(timezone.utc) + timedelta(seconds=1)),
        **kwargs,
    )


def test_freeze_replay_capture_replay_and_changed_trial_conflict(diagnostic):
    protocol = freeze(diagnostic)
    assert freeze(diagnostic) == protocol
    first = record(diagnostic, protocol, observation(diagnostic))
    assert record(diagnostic, protocol, observation(diagnostic)) == first
    with pytest.raises(DiagnosticConflict):
        record(
            diagnostic, protocol, observation(diagnostic, response="Changed response")
        )
    assert (
        get_connection()
        .execute("SELECT count(*) FROM diagnostic_observations")
        .fetchone()[0]
        == 1
    )
    assert (
        report(diagnostic, protocol)["report"]["groups"][0]["decision"]
        == "collect_evidence"
    )
    assert not get_connection().execute("SELECT 1 FROM belief_revisions").fetchone()
    assert (
        not get_connection()
        .execute("SELECT 1 FROM approval_effect_executions")
        .fetchone()
    )


def test_report_uses_stage_changes_and_retains_raw_provenance(diagnostic):
    protocol = freeze(diagnostic)
    control = observation(diagnostic)
    control["findings"]["representation"]["status"] = "contradicted"
    record(diagnostic, protocol, control)
    record(diagnostic, protocol, observation(diagnostic, 1))
    result = report(diagnostic, protocol)
    group = result["report"]["groups"][0]
    assert group["decision"] == "ready_for_fresh_scenario_review"
    assert group["reported_improved_scenarios"] == group["complete_scenarios"] == 1
    assert group["comparisons"][0]["reported_improvements"] == ["representation"]
    assert result["report"]["independent_confirmation"] == "unverified"
    assert "Operator-reported internal simulation" in result["text"]
    assert "Cost: unknown" in result["text"]
    assert "manufacturer_claim" in result["text"]
    assert "conversion lift" in result["text"]


@pytest.mark.parametrize(
    "failure",
    [
        "unknown",
        "unobserved",
        "failed",
        "conditions",
        "mode",
        "source_expired",
        "unsupported_claim",
        "regression",
    ],
)
def test_positive_summary_cannot_hide_missing_incompatible_or_adverse_evidence(
    diagnostic, failure
):
    protocol = freeze(diagnostic)
    before, after = observation(diagnostic), observation(diagnostic, 1)
    before["findings"]["representation"]["status"] = "contradicted"
    if failure in {"unknown", "unobserved"}:
        after["findings"]["offer_verification"]["status"] = failure
    elif failure == "failed":
        after["attempt_status"] = "failed"
        for finding in after["findings"].values():
            finding["status"] = "unobserved"
    elif failure == "conditions":
        after["conditions"]["budget"] = "Different budget"
    elif failure == "mode":
        after["conditions"].update(
            mode="assistant_observation", capture="operator_capture"
        )
    elif failure == "source_expired":
        after["occurred_at"] = (NOW - timedelta(days=1)).isoformat()
    elif failure == "unsupported_claim":
        after["material_unsupported_claims"] = ["Invented delivery date"]
    else:
        after["findings"]["constraint_fit"]["status"] = "contradicted"
    record(diagnostic, protocol, before)
    record(diagnostic, protocol, after)
    groups = report(diagnostic, protocol)["report"]["groups"]
    assert all(g["decision"] != "ready_for_fresh_scenario_review" for g in groups)
    assert sum(g["attempt_count"] for g in groups) == 2
    assert len(groups) == (2 if failure == "mode" else 1)


def test_repeat_trials_do_not_inflate_scenario_denominator_and_missing_scenarios_remain_visible(
    diagnostic,
):
    extra = {
        "id": "delivery",
        "version": "1",
        "buyer_task": "Deliver before Friday",
        "criteria": {s: "Verify " + s for s in STAGES},
    }
    p = freeze(diagnostic, scenarios=diagnostic[4]["scenarios"] + [extra])
    for trial in ("one", "two"):
        for side in (0, 1):
            record(diagnostic, p, observation(diagnostic, side, pair_id=trial))
    result = report(diagnostic, p)
    g = result["report"]["groups"][0]
    assert (
        g["attempt_count"],
        g["paired_trial_count"],
        g["complete_scenarios"],
        g["expected_scenarios"],
    ) == (4, 2, 1, 2)
    assert g["decision"] == "collect_evidence"
    assert "Unobserved buyer task" in result["text"]


@pytest.mark.parametrize(
    "change", ["tenant", "scenario", "variant", "source", "metric"]
)
def test_scope_substitution_is_rejected_before_write(diagnostic, change):
    p = freeze(diagnostic)
    value = observation(diagnostic)
    if change == "tenant":
        with pytest.raises(LookupError):
            diagnostic[0].observe(
                client_id="b",
                experiment_id=diagnostic[2]["id"],
                protocol_id=p["id"],
                observation=value,
                actor_id=ACTOR,
                authorize=lambda: ACTOR,
            )
    else:
        if change == "scenario":
            value["scenario_id"] = "missing"
        if change == "variant":
            value["variant_id"] = "foreign"
        if change == "source":
            value["findings"]["access"]["source_ids"] = ["foreign"]
        if change == "metric":
            value["source_metric_id"] = "foreign"
        with pytest.raises(ValueError):
            record(diagnostic, p, value)
    assert (
        not get_connection().execute("SELECT 1 FROM diagnostic_observations").fetchone()
    )


def test_live_representation_drift_blocks_new_capture_but_preserves_replay(diagnostic):
    p = freeze(diagnostic)
    value = observation(diagnostic)
    first = record(diagnostic, p, value)
    conn = get_connection()
    conn.execute(
        "UPDATE experiment_variants SET payload_json=? WHERE id=?",
        (json.dumps({"copy": "Changed"}), value["variant_id"]),
    )
    conn.commit()
    assert record(diagnostic, p, value) == first
    with pytest.raises(DiagnosticConflict):
        record(diagnostic, p, {**value, "pair_id": "new"})
    assert report(diagnostic, p)["report"]["representation_changed"] is True


def test_concurrent_capture_has_one_immutable_record(diagnostic):
    p = freeze(diagnostic)
    barrier = Barrier(2)

    def write(_):
        barrier.wait(timeout=10)
        try:
            return record(diagnostic, p, observation(diagnostic))
        finally:
            get_connection().close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(write, range(2)))
    assert rows[0] == rows[1]
    assert (
        get_connection()
        .execute("SELECT count(*) FROM diagnostic_observations")
        .fetchone()[0]
        == 1
    )


def test_caller_rollback_and_revocation_preserve_atomicity(diagnostic):
    conn = get_connection()
    conn.execute("BEGIN IMMEDIATE")
    freeze(diagnostic)
    conn.rollback()
    assert not conn.execute("SELECT 1 FROM diagnostic_protocols").fetchone()
    with pytest.raises(ValueError, match="actor"):
        diagnostic[0].freeze(
            client_id="a",
            experiment_id=diagnostic[2]["id"],
            definition=diagnostic[4],
            actor_id=ACTOR,
            authorize=lambda: "human:revoked",
        )
    assert not conn.execute("SELECT 1 FROM diagnostic_protocols").fetchone()


@pytest.mark.parametrize("table", ["diagnostic_protocols", "diagnostic_observations"])
@pytest.mark.parametrize("mutation", ["update", "delete", "replace", "replace_unique"])
def test_immutable_records_reject_sql_mutation(diagnostic, table, mutation):
    p = freeze(diagnostic)
    record(diagnostic, p, observation(diagnostic))
    conn = get_connection()
    row = dict(conn.execute(f"SELECT * FROM {table}").fetchone())
    with pytest.raises(sqlite3.IntegrityError):
        if mutation == "update":
            conn.execute(f"UPDATE {table} SET actor_id='forged'")
        elif mutation == "delete":
            conn.execute(f"DELETE FROM {table}")
        else:
            forged = {**row, "actor_id": "forged"}
            if mutation == "replace_unique":
                forged["id"] = "new-id"
            conn.execute(
                f"INSERT OR REPLACE INTO {table} ({','.join(forged)}) VALUES ({','.join('?' for _ in forged)})",
                tuple(forged.values()),
            )
    conn.rollback()
    assert dict(conn.execute(f"SELECT * FROM {table}").fetchone()) == row


def test_experiment_retention_guard_leaves_all_children_untouched(diagnostic):
    freeze(diagnostic)
    with pytest.raises(DiagnosticConflict):
        diagnostic[1].experiments.delete_experiment(
            experiment_id=diagnostic[2]["id"], client_id="a"
        )
    assert (
        len(diagnostic[1].experiments.list_variants(experiment_id=diagnostic[2]["id"]))
        == 2
    )


def test_authored_examples_cannot_claim_a_positive_test(diagnostic):
    p = freeze(diagnostic)
    for side in (0, 1):
        value = observation(diagnostic, side)
        value["conditions"]["capture"] = "authored_example"
        if side == 0:
            value["findings"]["representation"]["status"] = "contradicted"
        record(diagnostic, p, value)
    g = report(diagnostic, p)["report"]["groups"][0]
    assert g["decision"] == "example_only_collect_real_captures"
    assert g["label"] == "Authored example — no assistant run"


def test_expired_references_remain_visible_without_supporting_current_advice(
    diagnostic,
):
    p = freeze(diagnostic)
    record(diagnostic, p, observation(diagnostic))
    record(diagnostic, p, observation(diagnostic, 1))
    result = report(diagnostic, p, as_of=NOW + timedelta(days=1))
    group = result["report"]["groups"][0]
    assert group["complete_scenarios"] == 0
    assert "reference_needs_refresh" in group["comparisons"][0]["issues"]
    assert "reference_needs_refresh" in result["text"]


def test_confirmation_uses_new_tasks_and_retains_original_representations(diagnostic):
    p = freeze(diagnostic)
    with pytest.raises(ValueError, match="fresh"):
        freeze(diagnostic, phase="confirmation", parent_protocol_id=p["id"])
    scenario = {
        "id": "fresh-confirmation",
        "version": "1",
        "buyer_task": "Check afternoon reflections at a different viewing angle",
        "criteria": {s: "Verify " + s for s in STAGES},
    }
    confirmation = freeze(
        diagnostic,
        phase="confirmation",
        parent_protocol_id=p["id"],
        scenarios=[scenario],
    )
    assert confirmation["version"] == 2
    assert (
        report(diagnostic, confirmation)["report"]["independent_confirmation"]
        == "unverified"
    )
    assert report(diagnostic, confirmation)["report"]["groups"] == []


@pytest.mark.parametrize("target", ["criteria", "findings"])
def test_stage_removal_cannot_silently_shrink_measurement_contract(diagnostic, target):
    if target == "criteria":
        definition = deepcopy(diagnostic[4])
        del definition["scenarios"][0]["criteria"]["next_step"]
        with pytest.raises(ValueError):
            freeze(diagnostic, **definition)
    else:
        p = freeze(diagnostic)
        value = observation(diagnostic)
        del value["findings"]["next_step"]
        with pytest.raises(ValueError):
            record(diagnostic, p, value)


@pytest.mark.parametrize("after_commit", [False, True])
def test_lost_commit_ack_rolls_back_or_returns_original_protocol(
    diagnostic, monkeypatch, after_commit
):
    import infrastructure.db.experiment.diagnostics as store

    conn = get_connection()

    class FaultConnection:
        def __getattr__(self, name):
            return getattr(conn, name)

        def commit(self):
            if after_commit:
                conn.commit()
            raise RuntimeError("commit acknowledgement lost")

    monkeypatch.setattr(store, "get_connection", lambda: FaultConnection())
    with pytest.raises(RuntimeError):
        freeze(diagnostic)
    rows = list(conn.execute("SELECT id FROM diagnostic_protocols"))
    assert len(rows) == int(after_commit)
    monkeypatch.setattr(store, "get_connection", lambda: conn)
    recovered = freeze(diagnostic)
    assert conn.execute("SELECT count(*) FROM diagnostic_protocols").fetchone()[0] == 1
    if after_commit:
        assert recovered["id"] == rows[0]["id"]


def test_tv_demo_is_runnable_and_never_creates_provider_or_belief_evidence(tmp_path):
    from scripts.seed.seed_tv_diagnostic import create_demo

    set_database_path(tmp_path / "tv.db")
    init_db()
    _, result = create_demo(default_deps())
    g = result["report"]["groups"][0]
    assert (g["attempt_count"], g["paired_trial_count"], g["expected_scenarios"]) == (
        6,
        3,
        3,
    )
    assert g["decision"] == "example_only_collect_real_captures"
    assert g["reported_improved_scenarios"] == 0
    assert "QE55S95FATXXU" in result["text"]
    for table in ("provider_usage_requests", "belief_revisions", "agent_runs"):
        assert not get_connection().execute(f"SELECT 1 FROM {table}").fetchone()


def test_underlying_product_change_requires_a_new_protocol(diagnostic):
    p = freeze(diagnostic)
    diagnostic[1].clients.update_product(
        product_id="product-a", description="Different product facts"
    )
    with pytest.raises(DiagnosticConflict):
        record(diagnostic, p, observation(diagnostic))
    assert report(diagnostic, p)["report"]["representation_changed"] is True
    refreshed = freeze(diagnostic)
    assert refreshed["version"] == 2 and refreshed["id"] != p["id"]
    assert refreshed["product_snapshot"]["description"] == "Different product facts"


def test_swapping_control_and_candidate_cannot_relabel_the_baseline(diagnostic):
    with pytest.raises(ValueError, match="declared control"):
        freeze(
            diagnostic,
            control_variant_id=diagnostic[3][1]["id"],
            candidate_variant_id=diagnostic[3][0]["id"],
        )


def test_retrospective_capture_is_retained_without_claiming_preregistration(diagnostic):
    p = freeze(diagnostic)
    for side in (0, 1):
        record(
            diagnostic,
            p,
            observation(
                diagnostic, side, occurred_at=(NOW - timedelta(minutes=10)).isoformat()
            ),
        )
    group = report(diagnostic, p)["report"]["groups"][0]
    assert "capture_predates_frozen_protocol" in group["comparisons"][0]["issues"]
    assert group["decision"] == "collect_evidence"


def test_observation_limit_allows_exact_replay_without_accepting_new_trials(diagnostic):
    p = freeze(diagnostic)
    first_value = observation(diagnostic)
    first = record(diagnostic, p, first_value)
    for n in range(119):
        record(diagnostic, p, observation(diagnostic, pair_id=f"repeat-{n}"))
    assert record(diagnostic, p, first_value) == first
    with pytest.raises(ValueError, match="limit"):
        record(diagnostic, p, observation(diagnostic, pair_id="beyond-limit"))
    assert (
        get_connection()
        .execute("SELECT count(*) FROM diagnostic_observations")
        .fetchone()[0]
        == 120
    )


def test_history_keeps_old_captures_visible_after_a_new_protocol(diagnostic):
    first = freeze(diagnostic)
    second = freeze(diagnostic, proposed_repair="Different proposed wording")
    record(diagnostic, first, observation(diagnostic))
    historical = report(diagnostic, first)
    latest = diagnostic[0].report(
        client_id="a", experiment_id=diagnostic[2]["id"], authorize=lambda: ACTOR
    )
    assert historical["report"]["protocol"]["id"] == first["id"]
    assert historical["report"]["groups"][0]["attempt_count"] == 1
    assert latest["report"]["protocol"]["id"] == second["id"]
    assert latest["report"]["groups"] == []
    assert [version["version"] for version in latest["versions"]] == [2, 1]


@pytest.mark.parametrize(
    "text_override,metadata_override,expected_name,expected_description,expected_price,expected_url",
    [
        (
            "",
            {
                "price": 799,
                "offer_url": "https://merchant.example/candidate",
                "returns": {"days": 14},
            },
            "TV",
            "Original description",
            799,
            "https://merchant.example/candidate",
        ),
        (
            None,
            {"price": 0, "offer_url": ""},
            "TV",
            "Original description",
            0,
            "https://merchant.example/fallback",
        ),
        (
            "Revised",
            {"price": None, "offer_url": None, "url": None},
            "Revised",
            "Revised",
            None,
            None,
        ),
    ],
)
def test_reports_expose_frozen_effective_runner_inputs(
    diagnostic,
    text_override,
    metadata_override,
    expected_name,
    expected_description,
    expected_price,
    expected_url,
):
    from application.services.experiment.runner import _build_variant_product

    deps = diagnostic[1]
    product = deps.clients.update_product(
        product_id="product-a",
        description="Original description",
        metadata={
            "sku": "TV",
            "price": 999,
            "currency": "GBP",
            "offer_url": "https://merchant.example/current",
            "url": "https://merchant.example/fallback",
            "returns": {"days": 30, "fee": "unknown"},
        },
    )
    payload = {
        "name": text_override,
        "description": text_override,
        "metadata": metadata_override,
    }
    conn = get_connection()
    conn.execute(
        "UPDATE experiment_variants SET payload_json=? WHERE id=?",
        (json.dumps(payload), diagnostic[3][1]["id"]),
    )
    conn.commit()
    frozen = freeze(diagnostic)
    result = report(diagnostic, frozen)
    candidate = result["report"]["representations"]["candidate"]
    assert candidate["name"] == expected_name
    assert candidate["description"] == expected_description
    assert candidate["price"] == expected_price
    assert candidate["url"] == expected_url
    assert candidate["metadata"]["currency"] == "GBP"
    assert candidate["metadata"]["returns"] == metadata_override.get(
        "returns", {"days": 30, "fee": "unknown"}
    )
    control = result["report"]["representations"]["control"]
    assert (control["price"], control["url"]) == (
        999,
        "https://merchant.example/current",
    )
    sim, raw = _build_variant_product(product=product, variant={"payload": payload})
    assert {key: raw[key] for key in candidate} == candidate
    assert (sim.name, sim.description, sim.price, sim.url, sim.metadata) == (
        expected_name,
        expected_description,
        expected_price,
        expected_url,
        candidate["metadata"],
    )
    exported = result["text"].split("CANDIDATE:", 1)[1]
    for line in (
        f'Name: "{expected_name}"',
        f'Description: "{expected_description}"',
        f"Price: {json.dumps(expected_price)}",
        f"Offer URL: {json.dumps(expected_url)}",
        'Currency: "GBP"',
        '"returns":',
    ):
        assert line in exported
    deps.clients.update_product(
        product_id="product-a",
        description="Later description",
        metadata={"sku": "TV", "price": 5000},
    )
    assert (
        report(diagnostic, frozen)["report"]["representations"]
        == result["report"]["representations"]
    )

"""Observation identity, exact scope and serialized belief updates."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from api.composition import default_deps
from application.services.loop.belief_update_service import BeliefUpdateService
from shared.db.connection import get_connection, init_db, set_database_path


@pytest.fixture
def beliefs(tmp_path):
    set_database_path(tmp_path / "beliefs.db")
    init_db()
    deps = default_deps()
    for tenant in ("a", "b"):
        deps.clients.create_client(client_id=tenant, name=tenant)
        deps.clients.create_brand(
            brand_id=f"brand-{tenant}", client_id=tenant, name=tenant
        )
        deps.clients.create_product(
            product_id=f"product-{tenant}", brand_id=f"brand-{tenant}", name=tenant
        )
    return BeliefUpdateService(deps=deps), deps


def update(service, **kwargs):
    return service.update(
        client_id=kwargs.pop("client_id", "a"),
        hypothesis_key="fit",
        evidence=kwargs.pop(
            "evidence", {"source": "synthetic", "score": 0.5, "confidence": 0.5}
        ),
        **kwargs,
    )


def test_neutral_signal_and_confidence_labels(beliefs):
    service, _ = beliefs
    result = update(service)
    assert result["prior"] == result["posterior"] == 0.5
    assert result["confidence_kind"] == "heuristic_support_score"
    assert result["posterior_kind"] == "heuristic_belief_score"
    assert result["is_calibrated"] is False


def test_anonymous_replay_is_conservative_and_canonical(beliefs):
    service, _ = beliefs
    first = update(service)
    second = update(
        service, evidence={"confidence": 0.5, "score": 0.5, "source": "synthetic"}
    )
    assert first == second
    assert update(service, observation_id=first["observation_id"]) == first
    assert (
        get_connection().execute("SELECT count(*) FROM belief_revisions").fetchone()[0]
        == 1
    )


def test_same_identity_conflicts_on_changed_evidence_or_requested_prior(beliefs):
    service, _ = beliefs
    update(service, observation_id="case-1")
    for change in ({"evidence": {"score": 0.9}}, {"prior": 0.8}, {"likelihood": 0.9}):
        with pytest.raises(ValueError, match="conflict"):
            update(service, observation_id="case-1", **change)
    assert (
        get_connection().execute("SELECT count(*) FROM belief_revisions").fetchone()[0]
        == 1
    )


def test_replay_after_new_evidence_and_calibration_returns_original(beliefs):
    service, deps = beliefs
    first = update(service, observation_id="one", likelihood=0.75)
    later = update(service, observation_id="two", likelihood=0.75)
    deps.calibration_profiles.upsert_calibration_profile(
        client_id="a",
        provider="openrouter",
        metric_weights={"score_weight": 0.1},
        drift_score=0.9,
    )
    assert update(service, observation_id="one", likelihood=0.75) == first
    assert first["posterior"] == 0.75
    assert later["prior"] == 0.75 and later["posterior"] == pytest.approx(0.9)


def test_exact_null_scope_does_not_inherit_product_or_other_tenant_prior(beliefs):
    service, _ = beliefs
    scoped = update(service, brand_id="brand-a", product_id="product-a", likelihood=0.9)
    tenant = update(service)
    other = update(service, client_id="b")
    assert scoped["posterior"] == 0.9
    assert tenant["prior"] == other["prior"] == 0.5
    assert len({scoped["id"], tenant["id"], other["id"]}) == 3


@pytest.mark.parametrize(
    "scope",
    [
        {"brand_id": "brand-b"},
        {"product_id": "product-b"},
        {"brand_id": "brand-b", "product_id": "product-a"},
    ],
)
def test_foreign_scope_cannot_write_or_replay(beliefs, scope):
    service, _ = beliefs
    with pytest.raises(ValueError, match="scope"):
        update(service, **scope)
    assert (
        get_connection().execute("SELECT count(*) FROM belief_revisions").fetchone()[0]
        == 0
    )


@pytest.mark.parametrize("same", [True, False])
def test_concurrent_observations_are_deduplicated_or_serialized(beliefs, same):
    service, _ = beliefs
    barrier = Barrier(2)

    def write(index):
        barrier.wait(timeout=10)
        try:
            return update(
                service, observation_id="same" if same else str(index), likelihood=0.75
            )
        finally:
            get_connection().close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, range(2)))
    if same:
        assert results[0] == results[1]
    else:
        assert sorted(row["posterior"] for row in results) == pytest.approx([0.75, 0.9])
    assert get_connection().execute("SELECT count(*) FROM belief_revisions").fetchone()[
        0
    ] == (1 if same else 2)


def test_legacy_rows_are_preserved_and_not_reused_as_new_algorithm_prior(beliefs):
    service, deps = beliefs
    old = deps.belief_revisions.create_belief_revision(
        client_id="a",
        hypothesis_key="fit",
        prior=0.8,
        likelihood=0.9,
        posterior=0.99,
        confidence=0.95,
        evidence_ref={"old": True},
    )
    before = tuple(
        get_connection()
        .execute("SELECT * FROM belief_revisions WHERE id=?", (old["id"],))
        .fetchone()
    )
    current = update(service)
    assert current["prior"] == current["posterior"] == 0.5
    assert (
        tuple(
            get_connection()
            .execute("SELECT * FROM belief_revisions WHERE id=?", (old["id"],))
            .fetchone()
        )
        == before
    )
    reread = deps.belief_revisions.get_belief_revision(revision_id=old["id"])
    assert reread["confidence_kind"] == "legacy_heuristic_score"
    assert reread["is_calibrated"] is False


@pytest.mark.parametrize("value", [float("nan"), float("inf"), True, "0.7"])
def test_invalid_evidence_cannot_enter_learning_history(beliefs, value):
    service, _ = beliefs
    with pytest.raises(ValueError):
        update(service, evidence={"score": value})
    assert (
        get_connection().execute("SELECT count(*) FROM belief_revisions").fetchone()[0]
        == 0
    )


def test_replay_does_not_depend_on_available_calibration(beliefs, monkeypatch):
    service, _ = beliefs
    evidence = {"provider": "openrouter", "score": 0.8}
    first = update(service, observation_id="retry", evidence=evidence)

    def unavailable(**_):
        raise RuntimeError("calibration unavailable")

    monkeypatch.setattr(service, "_load_calibration", unavailable)
    assert update(service, observation_id="retry", evidence=evidence) == first


def validation(beliefs, *, mode="external"):
    from application.services.validation_service import ValidationService

    _, deps = beliefs
    service = ValidationService(deps=deps)
    job = service.create_job(
        client_id="a",
        entity_type="experiment_run",
        entity_id="exp",
        provider="openrouter",
        mode=mode,
        input_payload={},
    )
    return service, job


RESULT = {
    "winner_id": "candidate",
    "score": 0.8,
    "confidence": 0.8,
    "evidence_strength": "moderate",
}


def counts():
    return [
        get_connection().execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        for table in (
            "validation_results",
            "belief_revisions",
            "decision_events",
            "world_states",
        )
    ]


def test_validation_replay_and_changed_payload_do_not_duplicate_learning(beliefs):
    from fastapi import HTTPException

    service, job = validation(beliefs)
    first = service.submit_external_result(job_id=job["id"], structured_result=RESULT)
    retry = service.submit_external_result(job_id=job["id"], structured_result=RESULT)
    assert retry["result"] == first["result"]
    assert counts() == [1, 1, 1, 1]
    with pytest.raises(HTTPException) as exc:
        service.submit_external_result(
            job_id=job["id"], structured_result={**RESULT, "score": 0.2}
        )
    assert exc.value.status_code == 409
    assert counts() == [1, 1, 1, 1]
    state = beliefs[1].world_states.get_latest_world_state(client_id="a")["state"]
    revision = beliefs[1].belief_revisions.get_latest_belief_revision(client_id="a")
    assert state["belief_revision_id"] == revision["id"]
    assert state["is_calibrated"] is False
    assert state["confidence_kind"] == "heuristic_support_score"


@pytest.mark.parametrize("changed", [False, True])
def test_concurrent_validation_completion_has_one_result_and_projection(
    beliefs, changed
):
    from fastapi import HTTPException

    service, job = validation(beliefs)
    barrier = Barrier(2)

    def submit(index):
        barrier.wait(timeout=10)
        try:
            return service.submit_external_result(
                job_id=job["id"],
                structured_result={
                    **RESULT,
                    "score": 0.2 if changed and index else 0.8,
                },
            )["result"]
        except HTTPException as exc:
            assert exc.status_code == 409
            return None
        finally:
            get_connection().close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit, range(2)))
    assert counts() == [1, 1, 1, 1]
    if changed:
        assert sum(result is None for result in results) == 1
    else:
        assert results[0] == results[1]
    stored = beliefs[1].validation_results.get_latest_for_job(job_id=job["id"])
    learned = beliefs[1].belief_revisions.get_latest_belief_revision(client_id="a")
    assert learned["evidence_ref"]["score"] == stored["score"]


@pytest.mark.parametrize("fault", ["projection", "before_commit", "after_commit"])
def test_validation_completion_rolls_back_or_recovers_lost_ack(
    beliefs, monkeypatch, fault
):
    import infrastructure.db.validation.validation_results as result_store

    service, job = validation(beliefs)
    conn = get_connection()
    original_snapshot = service._state.snapshot

    class FaultConnection:
        def __getattr__(self, name):
            return getattr(conn, name)

        def commit(self):
            if fault == "after_commit":
                conn.commit()
            raise RuntimeError("lost completion")

    def failed_snapshot(**kwargs):
        original_snapshot(**kwargs)
        raise RuntimeError("lost completion")

    if fault == "projection":
        monkeypatch.setattr(service._state, "snapshot", failed_snapshot)
    else:
        monkeypatch.setattr(result_store, "get_connection", lambda: FaultConnection())
    with pytest.raises(RuntimeError, match="lost completion"):
        service.submit_external_result(job_id=job["id"], structured_result=RESULT)
    assert counts() == ([1, 1, 1, 1] if fault == "after_commit" else [0, 0, 0, 0])
    if fault != "after_commit":
        assert (
            beliefs[1].validation_jobs.get_job(job_id=job["id"])["status"]
            == "awaiting_external"
        )
    monkeypatch.setattr(service._state, "snapshot", original_snapshot)
    monkeypatch.setattr(result_store, "get_connection", lambda: conn)
    service.submit_external_result(job_id=job["id"], structured_result=RESULT)
    assert counts() == [1, 1, 1, 1]


def test_learning_completion_does_not_commit_caller_transaction(beliefs):
    service, job = validation(beliefs)
    conn = get_connection()
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("UPDATE clients SET name='uncommitted' WHERE id='a'")
    service.submit_external_result(job_id=job["id"], structured_result=RESULT)
    assert conn.in_transaction
    conn.rollback()
    assert counts() == [0, 0, 0, 0]
    assert conn.execute("SELECT name FROM clients WHERE id='a'").fetchone()[0] == "a"


def test_completed_in_app_retry_uses_result_without_transport(beliefs, monkeypatch):
    import application.services.validation_service as validation_module

    service, job = validation(beliefs, mode="in_app")
    calls = []

    def transport(**_):
        import json

        calls.append(1)
        return json.dumps(RESULT)

    monkeypatch.setattr(validation_module, "_run_validation_prompt", transport)
    first = service.run_job(job_id=job["id"])
    assert service.run_job(job_id=job["id"])["result"] == first["result"]
    assert calls == [1]
    assert counts() == [1, 1, 1, 1]


def test_observation_identity_is_scoped_to_hypothesis(beliefs):
    service, _ = beliefs
    first = update(service, observation_id="same", likelihood=0.9)
    other = service.update(
        client_id="a",
        hypothesis_key="different",
        evidence={"score": 0.5},
        observation_id="same",
    )
    assert first["id"] != other["id"]
    assert other["prior"] == 0.5


@pytest.mark.parametrize(
    "mutation", ["update", "delete", "replace_id", "replace_scope", "null_identity"]
)
def test_new_observations_cannot_be_overwritten_or_downgraded(beliefs, mutation):
    import sqlite3

    service, _ = beliefs
    row = update(service, observation_id="immutable")
    conn = get_connection()
    stored = dict(
        conn.execute(
            "SELECT * FROM belief_revisions WHERE id=?", (row["id"],)
        ).fetchone()
    )
    with pytest.raises(sqlite3.IntegrityError):
        if mutation in {"update", "null_identity"}:
            assignment = (
                "posterior=0.99"
                if mutation == "update"
                else "observation_id=NULL, observation_hash=NULL, algorithm_version=NULL"
            )
            conn.execute(
                f"UPDATE belief_revisions SET {assignment} WHERE id=?", (row["id"],)
            )
        elif mutation == "delete":
            conn.execute("DELETE FROM belief_revisions WHERE id=?", (row["id"],))
        else:
            changed = {**stored, "posterior": 0.99}
            if mutation == "replace_scope":
                changed["id"] = "replacement"
            conn.execute(
                f"INSERT OR REPLACE INTO belief_revisions ({','.join(changed)}) VALUES ({','.join('?' for _ in changed)})",
                tuple(changed.values()),
            )
    conn.rollback()
    assert (
        dict(
            conn.execute(
                "SELECT * FROM belief_revisions WHERE id=?", (row["id"],)
            ).fetchone()
        )
        == stored
    )


def test_validation_preserves_accepted_numeric_strings_and_large_source_payload(
    beliefs,
):
    service, job = validation(beliefs)
    payload = {
        **RESULT,
        "score": "0.8",
        "confidence": "0.8",
        "rationale_bullets": ["Source rationale " * 3000],
    }
    first = service.submit_external_result(job_id=job["id"], structured_result=payload)
    assert (
        service.submit_external_result(job_id=job["id"], structured_result=payload)[
            "result"
        ]
        == first["result"]
    )
    assert counts() == [1, 1, 1, 1]


def test_large_support_is_bounded_before_float_conversion(beliefs):
    result = update(beliefs[0], evidence={"score": 0.5, "support_size": 10**1000})
    assert result["posterior"] == 0.5
    assert 0 <= result["confidence"] <= 1


def test_legacy_metadata_cannot_forge_a_repaired_prior(beliefs):
    import sqlite3

    _, deps = beliefs
    legacy = deps.belief_revisions.create_belief_revision(
        client_id="a",
        hypothesis_key="fit",
        prior=0.8,
        likelihood=0.9,
        posterior=0.99,
        confidence=0.95,
    )
    conn = get_connection()
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "UPDATE belief_revisions SET algorithm_version='heuristic-belief.v2' WHERE id=?",
            (legacy["id"],),
        )
    conn.rollback()
    assert (
        conn.execute(
            "SELECT algorithm_version FROM belief_revisions WHERE id=?", (legacy["id"],)
        ).fetchone()[0]
        is None
    )

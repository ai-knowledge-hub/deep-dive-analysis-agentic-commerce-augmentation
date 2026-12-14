"""Synthetic status is read-only context, never observed evidence or authority."""

import hashlib

import infrastructure.db.experiment.experiments as experiments
import infrastructure.db.validation.validation_jobs as jobs
import infrastructure.db.validation.validation_results as results
from infrastructure.db.core.connection import get_connection
from tests.test_batteries_experiments_api import CLIENT_ID, PRODUCT_ID, client as client


def experiment():
    return experiments.create_experiment(
        client_id=CLIENT_ID, product_id=PRODUCT_ID, name="Saved comparison"
    )["id"]


def job(
    experiment_id,
    *,
    tenant=CLIENT_ID,
    status="completed",
    source="synthetic",
    entity="experiment_run",
    copies=1,
):
    row = jobs.create_job(
        client_id=tenant,
        brand_id=None,
        product_id=None,
        entity_type=entity,
        entity_id=experiment_id,
        provider="offline-fixture",
        mode="in_app_byok",
        model=None,
        prompt_version=None,
        status=status,
        input_payload={},
        requested_by=None,
    )
    if source is not None:
        for _ in range(copies):
            results.create_result(
                job_id=row["id"],
                provider="offline-fixture",
                model=None,
                structured_result={},
                raw_response=None,
                score=0.7,
                winner_id=None,
                evidence_strength=None,
                latency_ms=None,
                cost_usd=None,
                source=source,
            )
    return row["id"]


def digest():
    return hashlib.sha256("\n".join(get_connection().iterdump()).encode()).hexdigest()


def test_summary_keeps_synthetic_separate_and_reads_no_other_scope(client):
    target = experiment()
    job(target, copies=2)  # Multiple results must not multiply job membership.
    job(target, source="external_synthetic")
    job(target, status="failed")
    job(target, status="pending")
    job(target, source=None)
    job(target, source="observed")
    job(target, source="unrecognised")
    job(target, entity="simulation_run")
    job(target, tenant="client-other")
    job(experiment())
    before = digest()
    response = client.get(
        f"/experiments/{target}/validation-summary", params={"client_id": CLIENT_ID}
    )
    assert response.status_code == 200
    summary = response.json()["summary"]
    assert summary["synthetic_jobs_completed"] == 2
    assert summary["total_logged"] == summary["observed_signals_logged"] == 0
    assert summary["verified_runs"] == 0 and summary["progress"] == 0
    assert summary["unlock_ready"] is False
    other = client.get(
        f"/experiments/{target}/validation-summary",
        params={"client_id": "client-other"},
    )
    assert other.json()["summary"]["synthetic_jobs_completed"] == 0
    assert digest() == before


def test_summary_is_not_limited_to_recent_jobs_or_promoted_by_synthetic_volume(client):
    target = experiment()
    oldest = job(target)
    conn = get_connection()
    conn.execute(
        "UPDATE validation_jobs SET created_at='2001-01-01' WHERE id=?", (oldest,)
    )
    conn.commit()
    for _ in range(51):
        job(target, status="failed", source=None)
    summary = client.get(
        f"/experiments/{target}/validation-summary", params={"client_id": CLIENT_ID}
    ).json()["summary"]
    assert summary["synthetic_jobs_completed"] == 1
    assert summary["observed_runs_verified"] == 0
    assert not summary["unlock_ready"]


def test_many_completed_synthetic_jobs_cannot_unlock_observed_learning(client):
    target = experiment()
    for _ in range(11):
        job(target)
    summary = client.get(
        f"/experiments/{target}/validation-summary", params={"client_id": CLIENT_ID}
    ).json()["summary"]
    assert summary["synthetic_jobs_completed"] == 11
    assert summary["observed_progress"] == 0 and not summary["observed_unlock_ready"]

"""Historical acceptance never refreshes a claim about current external facts."""

from copy import deepcopy
from dataclasses import replace
from datetime import timedelta

import pytest

from domain.workflow import (
    CompletionStatus,
    EvidenceFreshnessBasis,
    OutcomeContractError,
    ReceiptStatus,
    completion_criteria_digest,
    completion_criteria_from_payload,
    completion_criteria_payload,
)
from tests.modules.test_workflow_outcomes import (
    NOW,
    _criteria,
    _decision,
    _evidence,
    _requirement,
    _result,
)


@pytest.mark.parametrize("basis", list(EvidenceFreshnessBasis))
@pytest.mark.parametrize("elapsed_days", [0.02, 3, 400])
def test_freshness_uses_the_criterion_basis(basis, elapsed_days):
    criteria = _criteria(
        schema_version="1.1",
        evidence_requirements=(_requirement(freshness_basis=basis),),
    )
    decision = _decision(
        criteria=criteria, evaluated_at=NOW + timedelta(days=elapsed_days)
    )
    complete = (
        elapsed_days < 1 / 24 or basis is EvidenceFreshnessBasis.RESULT_VALIDATION_TIME
    )
    assert decision.status is (
        CompletionStatus.COMPLETE if complete else CompletionStatus.INCOMPLETE
    )
    assert decision.stale_evidence_ids == (() if complete else ("evidence-1",))


def test_late_validation_cannot_rescue_evidence_that_was_already_expired():
    criteria = _criteria(
        schema_version="1.1",
        evidence_requirements=(
            _requirement(freshness_basis=EvidenceFreshnessBasis.RESULT_VALIDATION_TIME),
        ),
    )
    decision = _decision(
        criteria=criteria,
        results=(_result(validated_at=NOW + timedelta(hours=3)),),
        evaluated_at=NOW + timedelta(days=3),
    )
    assert decision.status is CompletionStatus.INCOMPLETE
    assert decision.stale_evidence_ids == ("evidence-1",)


@pytest.mark.parametrize("basis", list(EvidenceFreshnessBasis))
def test_historical_basis_does_not_bypass_receipt_verification(basis):
    criteria = _criteria(
        schema_version="1.1",
        evidence_requirements=(_requirement(freshness_basis=basis),),
    )
    decision = _decision(
        criteria=criteria,
        evidence=(_evidence(receipt_status=ReceiptStatus.PENDING),),
    )
    assert decision.status is CompletionStatus.INCOMPLETE
    assert decision.unverified_evidence_ids == ("evidence-1",)


def test_schema_v1_keeps_its_exact_payload_and_current_time_semantics():
    value = _criteria()
    payload = completion_criteria_payload(value)
    assert payload["evidence_requirements"] == [
        {
            "requirement_id": "requirement-a",
            "task_id": "task-a",
            "min_items": 1,
            "max_age_seconds": 3600,
            "require_verified_receipt": True,
            "allowed_source_types": ["provider_api"],
        }
    ]
    assert completion_criteria_from_payload(payload) == value
    assert (
        _decision(criteria=value, evaluated_at=NOW + timedelta(days=3)).status
        is CompletionStatus.INCOMPLETE
    )
    with pytest.raises(OutcomeContractError, match="schema 1.1"):
        replace(
            value,
            evidence_requirements=(
                _requirement(
                    freshness_basis=EvidenceFreshnessBasis.RESULT_VALIDATION_TIME
                ),
            ),
        )


def test_versioned_basis_is_hashed_and_strictly_parsed():
    value = _criteria(
        schema_version="1.1",
        evidence_requirements=(
            _requirement(freshness_basis=EvidenceFreshnessBasis.RESULT_VALIDATION_TIME),
        ),
    )
    payload = completion_criteria_payload(value)
    assert (
        payload["evidence_requirements"][0]["freshness_basis"]
        == "result_validation_time"
    )
    assert completion_criteria_from_payload(payload) == value
    current = replace(value, evidence_requirements=(_requirement(),))
    assert completion_criteria_digest(current) != completion_criteria_digest(value)
    for mutation in ("missing", "unknown", "downgrade"):
        bad = deepcopy(payload)
        if mutation == "missing":
            del bad["evidence_requirements"][0]["freshness_basis"]
        elif mutation == "unknown":
            bad["evidence_requirements"][0]["freshness_basis"] = "always_fresh"
        else:
            bad["schema_version"] = "1.0"
        with pytest.raises(OutcomeContractError):
            completion_criteria_from_payload(bad)

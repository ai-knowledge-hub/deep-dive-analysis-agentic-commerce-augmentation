from __future__ import annotations

import logging
from typing import Any, Callable, Dict, Optional

from application.ports.deps import AppDeps


from domain.evidence.beliefs import (
    bayesian_posterior as bayesian_posterior,
    clamp as clamp,
    observation_request,
)


logger = logging.getLogger(__name__)


class BeliefUpdateService:
    def __init__(self, *, deps: AppDeps) -> None:
        self._deps = deps

    def update(
        self,
        *,
        client_id: str,
        brand_id: Optional[str] = None,
        product_id: Optional[str] = None,
        hypothesis_key: str,
        evidence: Dict[str, Any],
        prior: Optional[float] = None,
        likelihood: Optional[float] = None,
        observation_id: Optional[str] = None,
        on_record: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> Dict[str, Any]:
        if type(hypothesis_key) is not str or not hypothesis_key.strip():
            raise ValueError("hypothesis_key must be nonempty")
        evidence, identity, digest = observation_request(
            evidence, observation_id, prior, likelihood
        )

        def calculate_scores():
            evidence_likelihood = (
                float(likelihood)
                if likelihood is not None
                else self._weighted_likelihood(
                    evidence=evidence, client_id=client_id, brand_id=brand_id
                )
            )
            confidence = self._confidence_score(
                evidence=evidence,
                likelihood=evidence_likelihood,
                client_id=client_id,
                brand_id=brand_id,
            )
            return evidence_likelihood, confidence

        revision = self._deps.belief_revisions.record_belief_observation(
            client_id=client_id,
            brand_id=brand_id,
            product_id=product_id,
            hypothesis_key=hypothesis_key,
            observation_id=identity,
            observation_hash=digest,
            evidence_ref=evidence,
            initial_prior=prior,
            calculate_scores=calculate_scores,
            on_record=on_record,
        )
        logger.info(
            "belief_observation revision_id=%s algorithm=%s",
            revision["id"],
            revision["algorithm_version"],
        )
        return revision

    def _weighted_likelihood(
        self,
        *,
        evidence: Dict[str, Any],
        client_id: str,
        brand_id: Optional[str],
    ) -> float:
        source = str(evidence.get("source") or "synthetic").lower()
        provider = str(evidence.get("provider") or "").lower()
        score = clamp(float(evidence.get("score", 0.5)))
        model_confidence = clamp(float(evidence.get("confidence", 0.5)))
        if source in {"observed", "external"}:
            source_weight = 0.75
        elif source in {"synthetic", "in_app", "external_synthetic"}:
            source_weight = 0.45
        else:
            source_weight = 0.55
        profile = self._load_calibration(
            client_id=client_id, brand_id=brand_id, provider=provider
        )
        weights = (profile or {}).get("metric_weights") or {}
        score_weight = float(weights.get("score_weight", 1.0))
        confidence_weight = float(weights.get("confidence_weight", 1.0))
        # Confidence attenuates directional evidence; it is not evidence of success.
        reliability = clamp(
            source_weight
            * (0.65 * score_weight + 0.35 * model_confidence * confidence_weight)
        )
        drift = clamp(float((profile or {}).get("drift_score", 0.0)))
        return clamp(0.5 + (score - 0.5) * reliability * (1.0 - drift))

    def _confidence_score(
        self,
        *,
        evidence: Dict[str, Any],
        likelihood: float,
        client_id: str,
        brand_id: Optional[str],
    ) -> float:
        source = str(evidence.get("source") or "synthetic").lower()
        provider = str(evidence.get("provider") or "").lower()
        support_size = max(1, int(evidence.get("support_size", 1)))
        support_factor = min(10, support_size) / 10.0
        source_factor = 0.85 if source in {"observed", "external"} else 0.55
        confidence = clamp(
            (likelihood * 0.5) + (support_factor * 0.25) + (source_factor * 0.25)
        )
        profile = self._load_calibration(
            client_id=client_id, brand_id=brand_id, provider=provider
        )
        drift_score = float((profile or {}).get("drift_score", 0.0))
        return clamp(confidence - max(0.0, min(0.2, drift_score * 0.2)))

    def _load_calibration(
        self,
        *,
        client_id: str,
        brand_id: Optional[str],
        provider: str,
    ) -> Dict[str, Any] | None:
        if not provider:
            return None
        scoped = self._deps.calibration_profiles.get_calibration_profile(
            client_id=client_id,
            brand_id=brand_id,
            provider=provider,
        )
        if scoped:
            return scoped
        return self._deps.calibration_profiles.get_calibration_profile(
            client_id=client_id,
            brand_id=None,
            provider=provider,
        )


__all__ = ["BeliefUpdateService", "bayesian_posterior", "clamp"]

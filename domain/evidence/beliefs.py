"""Versioned heuristic belief evidence; these scores are not calibrated probabilities."""

import hashlib
import json
import math


ALGORITHM_VERSION = "heuristic-belief.v2"


class BeliefObservationConflict(ValueError):
    """The same observation cannot attest different evidence or update inputs."""


def clamp(value: float, minimum: float = 0.0, maximum: float = 1.0) -> float:
    return max(minimum, min(maximum, value))


def bayesian_posterior(prior: float, likelihood: float) -> float:
    prior, likelihood = clamp(prior), clamp(likelihood)
    denominator = prior * likelihood + (1 - prior) * (1 - likelihood)
    return clamp(prior * likelihood / denominator) if denominator > 0 else prior


def canonical_json(value) -> str:
    try:
        encoded = json.dumps(
            value, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("Belief evidence must be finite JSON") from exc
    if len(encoded.encode()) > 32768:
        raise ValueError("Belief evidence exceeds 32 KiB")
    return encoded


def probability(value, name: str) -> float:
    if (
        type(value) not in (int, float)
        or not 0 <= value <= 1
        or not math.isfinite(value)
    ):
        raise ValueError(f"{name} must be a finite number between zero and one")
    return float(value)


def observation_request(evidence: dict, observation_id, prior, likelihood):
    if type(evidence) is not dict:
        raise ValueError("Belief evidence must be an object")
    payload = json.loads(canonical_json(evidence))
    for name in ("score", "confidence"):
        if name in payload:
            payload[name] = probability(payload[name], name)
    if "support_size" in payload and (
        type(payload["support_size"]) is not int or payload["support_size"] < 0
    ):
        raise ValueError("support_size must be a nonnegative integer")
    for name, value in (("prior", prior), ("likelihood", likelihood)):
        if value is not None:
            probability(value, name)
    encoded = canonical_json(
        {
            "evidence": payload,
            "prior": float(prior) if prior is not None else None,
            "likelihood": float(likelihood) if likelihood is not None else None,
        }
    )
    digest = hashlib.sha256(encoded.encode()).hexdigest()
    if observation_id is None:
        identity = (
            "content:" + hashlib.sha256(canonical_json(payload).encode()).hexdigest()
        )
    else:
        if (
            type(observation_id) is not str
            or not 1 <= len(observation_id) <= 200
            or observation_id.strip() != observation_id
            or any(ord(c) < 32 for c in observation_id)
        ):
            raise ValueError("observation_id must be a bounded nonempty identifier")
        identity = observation_id
    return payload, identity, digest


def score_metadata(version: str | None) -> dict:
    current = version == ALGORITHM_VERSION
    return {
        "algorithm_version": version or "legacy.heuristic.v1",
        "confidence_kind": "heuristic_support_score"
        if current
        else "legacy_heuristic_score",
        "posterior_kind": "heuristic_belief_score"
        if current
        else "legacy_heuristic_score",
        "is_calibrated": False,
    }

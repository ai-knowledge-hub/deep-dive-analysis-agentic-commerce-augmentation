"""Legacy OpenRouter v1 ledger codec; never execution or completion authority."""

from decimal import Decimal, localcontext

from domain.workflow.model_usage import charge_amount, IDENTIFIER


COVERAGE = "instrumented_openrouter_requests_only"
UNIT = "openrouter_credits"
OBSERVATION_FIELDS = frozenset(
    {
        "provider_request_id",
        "observed_model",
        "charge",
        "upstream_inference_cost",
        "is_byok",
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "outcome",
    }
)


def validate_observation(observation: dict) -> None:
    if type(observation) is not dict or set(observation) != OBSERVATION_FIELDS:
        raise ValueError("Provider usage requires the exact observation contract")
    if type(observation["outcome"]) is not str or observation["outcome"] not in {
        "response",
        "provider_error",
        "request_failed",
        "invalid_response",
        "usage_unavailable",
    }:
        raise ValueError("Provider usage outcome is unsupported")
    for field in ("charge", "upstream_inference_cost"):
        value = observation[field]
        if value is not None and (
            type(value) is not str or charge_amount(value) != value
        ):
            raise ValueError("Provider usage charge must be canonical and nonnegative")
    if observation["charge"] is not None and (
        observation["outcome"] != "response"
        or observation["provider_request_id"] is None
    ):
        raise ValueError("A reported charge requires a provider response identity")
    for field in ("provider_request_id", "observed_model"):
        value = observation[field]
        if value is not None and (
            type(value) is not str or not IDENTIFIER.fullmatch(value)
        ):
            raise ValueError("Provider usage identity is invalid")
    for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
        value = observation[field]
        if value is not None and (type(value) is not int or not 0 <= value <= 10**12):
            raise ValueError("Provider usage token count is invalid")
    if observation["is_byok"] is not None and type(observation["is_byok"]) is not bool:
        raise ValueError("Provider usage billing mode is invalid")


def summarize_charges(rows: list[dict], *, total_count: int) -> dict:
    reported = [row for row in rows if row.get("charge") is not None]
    with localcontext() as context:
        context.prec = 64
        charge = sum((Decimal(row["charge"]) for row in reported), Decimal(0))
    missing = len(rows) - len(reported)
    truncated = total_count > len(rows)
    token_fields = ("prompt_tokens", "completion_tokens", "total_tokens")
    tokens = {
        field: sum(row[field] for row in rows if row.get(field) is not None)
        if any(row.get(field) is not None for row in rows)
        else None
        for field in token_fields
    }
    return {
        "contract": "provider-usage-observation.v1",
        "coverage": COVERAGE,
        "unit": UNIT,
        "state": "unavailable"
        if not rows
        else "partial"
        if missing or truncated
        else "observed",
        "observed_charge": format(charge, "f") if reported else None,
        "total_request_count": total_count,
        "included_request_count": len(rows),
        "included_reported_request_count": len(reported),
        "included_unreported_request_count": missing,
        "has_more": truncated,
        "hard_spend_cap_certified": False,
        "observed_token_counts": tokens,
        "token_counts_complete": bool(rows)
        and not truncated
        and all(row.get(field) is not None for row in rows for field in token_fields),
        "requests": rows,
    }

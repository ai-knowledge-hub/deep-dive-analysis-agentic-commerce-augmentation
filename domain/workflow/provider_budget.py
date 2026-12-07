"""Provider-budget evidence, distinct from a spend reservation or approval."""

from datetime import datetime, timezone
from decimal import Decimal, localcontext
import re

from domain.workflow.provider_usage import charge_amount
from domain.workflow.provider_errors import (
    ProviderBudgetBlocked,
    ProviderCounterMismatch,
    ProviderCounterPending,
)


COUNTER_TOLERANCE = Decimal("0.000000001")
FINGERPRINT = re.compile(r"[0-9a-f]{64}\Z")
KEY_FIELDS = frozenset(
    {
        "limit",
        "limit_remaining",
        "limit_reset",
        "usage",
        "byok_usage",
        "include_byok_in_limit",
        "is_management_key",
        "is_provisioning_key",
        "expires_at",
    }
)
SNAPSHOT_FIELDS = KEY_FIELDS | {"contract", "credential_fingerprint", "observed_at"}
CREDIT_ONLY_POLICY = {
    "budget_policy": "openrouter_credits_only",
    "external_provider_cost_covered": False,
}


def declaration_credit_only(declaration):
    contract = declaration.get("contract")
    if contract == "provider-budget-declaration.v1":
        if any(field in declaration for field in CREDIT_ONLY_POLICY):
            raise ValueError("Legacy provider budget policy cannot be substituted")
        return False
    if contract == "provider-budget-declaration.v2" and all(
        type(declaration.get(field)) is type(value) and declaration[field] == value
        for field, value in CREDIT_ONLY_POLICY.items()
    ):
        return True
    raise ValueError("Provider budget declaration policy is unsupported")


def policy_credit_only(policy):
    if policy.get("contract") == "provider-budget-recovery-policy.v1":
        if all(
            type(policy.get(k)) is type(v) and policy[k] == v
            for k, v in CREDIT_ONLY_POLICY.items()
        ):
            return True
        raise ValueError("Recovery budget policy is unsupported")
    return declaration_credit_only(policy)


def credit_ceiling(value):
    amount = charge_amount(value)
    if amount is None or Decimal(amount) <= 0:
        raise ValueError("A positive finite provider credit ceiling is required")
    return amount


def instant(value):
    if type(value) is not str or len(value) > 50:
        raise ValueError("Provider observation timestamp is invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Provider observation timestamp is invalid") from None
    if parsed.tzinfo is None:
        raise ValueError("Provider observation timestamp must have a timezone")
    return parsed


def validate_snapshot(snapshot, *, fresh=False, now=None):
    if type(snapshot) is not dict or set(snapshot) != SNAPSHOT_FIELDS:
        raise ValueError("Provider key evidence requires the exact metadata contract")
    if snapshot["contract"] != "openrouter-key-budget.v1":
        raise ValueError("Provider key evidence contract is unsupported")
    fingerprint = snapshot["credential_fingerprint"]
    if type(fingerprint) is not str or not FINGERPRINT.fullmatch(fingerprint):
        raise ValueError("Provider credential fingerprint is invalid")
    for field in ("limit", "limit_remaining", "usage", "byok_usage"):
        value = snapshot[field]
        if value is None and field in {"limit", "limit_remaining"}:
            continue
        if type(value) is not str or charge_amount(value) != value:
            raise ValueError(
                "Provider budget counters must be canonical and nonnegative"
            )
    for field in ("include_byok_in_limit", "is_management_key", "is_provisioning_key"):
        if type(snapshot[field]) is not bool:
            raise ValueError("Provider key flags are incomplete")
    if snapshot["limit_reset"] not in (None, "daily", "weekly", "monthly"):
        raise ValueError("Provider key reset policy is unsupported")
    if snapshot["expires_at"] is not None:
        instant(snapshot["expires_at"])
    observed = instant(snapshot["observed_at"])
    if fresh:
        age = ((now or datetime.now(timezone.utc)) - observed).total_seconds()
        if not -5 <= age <= 30:
            raise ValueError("Provider key evidence is stale")


def key_blockers(
    snapshot, *, ceiling, unused=False, dispatch=False, now=None, credit_only=False
):
    if type(credit_only) is not bool:
        raise ValueError("Provider budget policy must be explicit")
    validate_snapshot(snapshot, fresh=True, now=now)
    maximum = Decimal(credit_ceiling(ceiling))
    blockers = []
    limit = snapshot["limit"]
    remaining = snapshot["limit_remaining"]
    usage = Decimal(snapshot["usage"])
    if limit is None or remaining is None:
        blockers.append("provider_key_is_uncapped")
    else:
        with localcontext() as context:
            context.prec = 64
            cap, left = Decimal(limit), Decimal(remaining)
            if not 0 < cap <= maximum:
                blockers.append("provider_key_limit_exceeds_declaration")
            if abs((cap - usage) - left) > COUNTER_TOLERANCE:
                blockers.append("provider_key_counters_do_not_reconcile")
            if dispatch and (left <= 0 or usage >= maximum):
                blockers.append("provider_budget_exhausted")
    if usage > maximum:
        blockers.append("observed_provider_usage_exceeds_declaration")
    if snapshot["limit_reset"] is not None:
        blockers.append("provider_key_budget_resets")
    # This flag controls accounting, not whether BYOK routing is configured.
    # Credit-only evidence still rejects every observed BYOK charge below.
    if not credit_only and not snapshot["include_byok_in_limit"]:
        blockers.append("provider_key_excludes_byok_from_limit")
    if Decimal(snapshot["byok_usage"]) != 0:
        blockers.append("external_byok_cost_is_unverified")
    if snapshot["is_management_key"] or snapshot["is_provisioning_key"]:
        blockers.append("management_credentials_are_not_execution_credentials")
    if snapshot["expires_at"] is not None and instant(snapshot["expires_at"]) <= (
        now or datetime.now(timezone.utc)
    ):
        blockers.append("provider_key_has_expired")
    if unused and usage != 0:
        blockers.append("provider_key_has_prior_usage")
    return blockers


def require_key(
    snapshot, *, ceiling, unused=False, dispatch=False, now=None, credit_only=False
):
    blockers = key_blockers(
        snapshot,
        ceiling=ceiling,
        unused=unused,
        dispatch=dispatch,
        now=now,
        credit_only=credit_only,
    )
    if blockers:
        raise ProviderBudgetBlocked(
            "Provider budget evidence blocked: " + ", ".join(blockers)
        )


def verify_charges(usage, *, ceiling, provider_usage):
    if usage["has_more"] or not usage["total_request_count"]:
        raise ProviderBudgetBlocked(
            "Complete, nonempty provider request evidence is required"
        )
    if usage["included_unreported_request_count"]:
        raise ProviderBudgetBlocked(
            "Unknown provider charges cannot establish a budget outcome"
        )
    if any(row.get("is_byok") is not False for row in usage["requests"]):
        raise ProviderBudgetBlocked(
            "External or unknown BYOK charges cannot establish a budget outcome"
        )
    total = Decimal(usage["observed_charge"])
    actual = Decimal(provider_usage)
    with localcontext() as context:
        context.prec = 64
        if total > Decimal(ceiling) or actual > Decimal(ceiling):
            raise ProviderBudgetBlocked(
                "Actual provider charges exceed the predeclared ceiling"
            )
        if total - actual > COUNTER_TOLERANCE:
            raise ProviderCounterPending(
                "Provider counter and request charges do not reconcile: provider counter is pending"
            )
        if actual - total > COUNTER_TOLERANCE:
            raise ProviderCounterMismatch(
                "Provider counter and request charges do not reconcile: unaccounted provider usage"
            )
    return {
        "status": "recorded_within_declared_ceiling",
        "unit": "openrouter_credits",
        "ceiling": ceiling,
        "request_charge": usage["observed_charge"],
        "provider_key_usage": provider_usage,
        "request_count": usage["total_request_count"],
        "counter_tolerance": str(COUNTER_TOLERANCE),
        "hard_spend_cap_certified": False,
        "phase2_exit_certified": False,
    }

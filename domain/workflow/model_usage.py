"""Provider-neutral transport accounting contracts, without provider API fields."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
import re
from typing import Callable, Protocol

IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./:@~-]{0,199}\Z")


def charge_amount(value: object) -> str | None:
    if type(value) is int and value.bit_length() > 256:
        return None
    if type(value) not in {int, float, str} or len(str(value)) > 80:
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    if not amount.is_finite() or amount < 0 or amount > Decimal("1000000000"):
        return None
    if amount.as_tuple().exponent < -18:
        return None
    if not amount:
        return "0"
    text = format(amount, "f")
    return (text.rstrip("0").rstrip(".") if "." in text else text) or "0"


@dataclass(frozen=True)
class AccountingCapabilities:
    provider: str
    unit: str
    reported_charges: bool = False
    estimated_charges: bool = False
    cumulative_counter: bool = False
    provider_key_limit: bool = False

    def __post_init__(self):
        for value in (self.provider, self.unit):
            if type(value) is not str or not IDENTIFIER.fullmatch(value):
                raise ValueError("Accounting capability identity is invalid")
        if any(
            type(value) is not bool
            for value in (
                self.reported_charges,
                self.estimated_charges,
                self.cumulative_counter,
                self.provider_key_limit,
            )
        ):
            raise ValueError("Accounting capabilities must be explicit booleans")


@dataclass(frozen=True)
class ModelRequest:
    provider: str
    unit: str
    requested_model: str
    request_hash: str
    request_ordinal: int | None = None

    def __post_init__(self):
        if self.request_ordinal is not None and (
            type(self.request_ordinal) is not int
            or not 0 <= self.request_ordinal < 1000
        ):
            raise ValueError("Model request ordinal is invalid")
        for value in (self.provider, self.unit, self.requested_model):
            if type(value) is not str or not IDENTIFIER.fullmatch(value):
                raise ValueError("Model request identity is invalid")
        if type(self.request_hash) is not str or not re.fullmatch(
            r"[0-9a-f]{64}", self.request_hash
        ):
            raise ValueError("Model request hash is invalid")


@dataclass(frozen=True)
class ModelUsage:
    provider: str
    unit: str
    outcome: str
    provider_request_id: str | None = None
    observed_model: str | None = None
    amount: str | None = None
    amount_basis: str = "unknown"
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    billing_route: str = "unknown"
    upstream_amount: str | None = None
    upstream_unit: str | None = None

    def __post_init__(self):
        for value in (self.provider, self.unit):
            if type(value) is not str or not IDENTIFIER.fullmatch(value):
                raise ValueError("Model usage identity is invalid")
        for value in (self.provider_request_id, self.observed_model):
            if value is not None and (
                type(value) is not str or not IDENTIFIER.fullmatch(value)
            ):
                raise ValueError("Model response identity is invalid")
        if type(self.outcome) is not str or self.outcome not in {
            "response",
            "provider_error",
            "request_failed",
            "invalid_response",
            "usage_unavailable",
        }:
            raise ValueError("Model usage outcome is unsupported")
        if type(self.billing_route) is not str or self.billing_route not in {
            "account",
            "external",
            "unknown",
        }:
            raise ValueError("Model billing route is unsupported")
        if type(self.amount_basis) is not str or self.amount_basis not in {
            "reported",
            "estimated",
            "unknown",
        }:
            raise ValueError("Model charge basis is unsupported")
        for amount in (self.amount, self.upstream_amount):
            if amount is not None and (
                type(amount) is not str or charge_amount(amount) != amount
            ):
                raise ValueError("Model charge is invalid")
        if (self.upstream_amount is None) != (self.upstream_unit is None):
            raise ValueError("An upstream amount requires its own unit")
        if self.upstream_unit is not None and (
            type(self.upstream_unit) is not str
            or not IDENTIFIER.fullmatch(self.upstream_unit)
        ):
            raise ValueError("Upstream charge unit is invalid")
        if (self.amount is None) != (self.amount_basis == "unknown"):
            raise ValueError("Model charge basis does not match its amount")
        if self.amount is not None and (
            self.outcome != "response" or self.provider_request_id is None
        ):
            raise ValueError("Model charge requires response identity")
        for count in (self.input_tokens, self.output_tokens, self.total_tokens):
            if count is not None and (
                type(count) is not int or not 0 <= count <= 10**12
            ):
                raise ValueError("Model token count is invalid")


class ModelUsageSink(Protocol):
    """Admission owns budget policy; settlement is observation, never authority."""

    capabilities: AccountingCapabilities

    def require_provider(self, provider: str) -> None: ...

    def admit(
        self,
        request: ModelRequest,
        *,
        call_id: str,
        credential_fingerprint: str | None,
        read_budget: Callable | None,
    ) -> None: ...

    def settle(self, *, call_id: str, usage: ModelUsage, checkpoint=None) -> None: ...


def reported_total(
    observations: list[ModelUsage], *, provider: str, unit: str
) -> str | None:
    """Never mix units/providers, estimates, or unknown costs into actual spend."""
    if any(item.provider != provider or item.unit != unit for item in observations):
        raise ValueError("Usage totals require one provider and unit")
    with localcontext() as context:
        context.prec = 64
        total = Decimal(0)
        for usage in observations:
            if usage.amount_basis != "reported":
                return None
            total += Decimal(usage.amount)
        return format(total, "f") if observations else None

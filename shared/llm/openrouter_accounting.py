"""OpenRouter response parsing and legacy v1/v2 accounting policy adapter."""

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import time
from typing import Callable

from domain.workflow.model_usage import AccountingCapabilities, ModelRequest, ModelUsage
from domain.workflow.provider_usage import charge_amount, IDENTIFIER
from domain.workflow.provider_errors import ProviderCounterPending
from shared.llm.accounting import model_request, RequestObservation
from shared.llm.response_checkpoint import raise_checkpoint_pending

COUNTER_RECHECK_DELAYS = (0.25, 0.75, 1.5)


def _identifier(value: object) -> str | None:
    return value if type(value) is str and IDENTIFIER.fullmatch(value) else None


def _count(value: object) -> int | None:
    return value if type(value) is int and 0 <= value <= 10**12 else None


def openrouter_observation(data: object, *, outcome: str) -> dict:
    body = data if type(data) is dict else {}
    usage = body.get("usage")
    usage = usage if type(usage) is dict else {}
    request_id = _identifier(body.get("id"))
    # A charge without a provider request identity is not attributable evidence.
    amount = (
        charge_amount(usage.get("cost"))
        if outcome == "response" and request_id
        else None
    )
    details = usage.get("cost_details")
    details = details if type(details) is dict else {}
    return {
        "provider_request_id": request_id,
        "observed_model": _identifier(body.get("model")),
        "charge": amount,
        "upstream_inference_cost": charge_amount(details.get("upstream_inference_cost"))
        if outcome == "response"
        else None,
        "is_byok": usage.get("is_byok") if type(usage.get("is_byok")) is bool else None,
        "prompt_tokens": _count(usage.get("prompt_tokens")),
        "completion_tokens": _count(usage.get("completion_tokens")),
        "total_tokens": _count(usage.get("total_tokens")),
        "outcome": outcome,
    }


def normalize_usage(data: object, *, outcome: str) -> ModelUsage:
    legacy = openrouter_observation(data, outcome=outcome)
    route = legacy["is_byok"]
    return ModelUsage(
        provider="openrouter",
        unit="openrouter_credits",
        outcome=outcome,
        provider_request_id=legacy["provider_request_id"],
        observed_model=legacy["observed_model"],
        amount=legacy["charge"],
        amount_basis="reported" if legacy["charge"] is not None else "unknown",
        input_tokens=legacy["prompt_tokens"],
        output_tokens=legacy["completion_tokens"],
        total_tokens=legacy["total_tokens"],
        billing_route="external"
        if route is True
        else "account"
        if route is False
        else "unknown",
        upstream_amount=legacy["upstream_inference_cost"],
        upstream_unit="openrouter_upstream_cost"
        if legacy["upstream_inference_cost"] is not None
        else None,
    )


def legacy_observation(usage: ModelUsage) -> dict:
    if usage.provider != "openrouter" or usage.unit != "openrouter_credits":
        raise ValueError(
            "Legacy OpenRouter storage cannot record another provider or unit"
        )
    if usage.amount_basis == "estimated":
        raise ValueError("An estimated cost cannot become a reported provider charge")
    if (
        usage.upstream_amount is not None
        and usage.upstream_unit != "openrouter_upstream_cost"
    ):
        raise ValueError("Legacy OpenRouter upstream cost has another unit")
    return {
        "provider_request_id": usage.provider_request_id,
        "observed_model": usage.observed_model,
        "charge": usage.amount,
        "upstream_inference_cost": usage.upstream_amount,
        "is_byok": {"account": False, "external": True, "unknown": None}[
            usage.billing_route
        ],
        "prompt_tokens": usage.input_tokens,
        "completion_tokens": usage.output_tokens,
        "total_tokens": usage.total_tokens,
        "outcome": usage.outcome,
    }


@dataclass
class LegacyOpenRouterAccounting:
    capabilities = AccountingCapabilities(
        "openrouter",
        "openrouter_credits",
        reported_charges=True,
        cumulative_counter=True,
        provider_key_limit=True,
    )
    recorder: Callable | None = None
    policy_reader: Callable | None = None
    budget_enrolled: bool = False

    def require_provider(self, provider):
        # Observing OpenRouter usage does not enroll legacy runs in its budget.
        # Other configured providers retain their unenrolled execution path;
        # model_request and legacy_observation still reject foreign usage.
        if self.budget_enrolled and provider != "openrouter":
            raise ValueError(
                "Enrolled provider budget does not cover this model or embedding provider"
            )

    def admit(self, request, *, call_id, credential_fingerprint, read_budget):
        if request.provider != "openrouter" or request.unit != "openrouter_credits":
            raise ValueError(
                "Legacy accounting does not support this provider and unit"
            )
        if self.recorder is None:
            return
        for attempt in range(len(COUNTER_RECHECK_DELAYS) + 1):
            policy = (
                self.policy_reader(credential_fingerprint)
                if self.policy_reader
                else None
            )
            if policy is not None and read_budget is None:
                raise ValueError("Predeclared budget requires fresh provider metadata")
            snapshot = read_budget() if policy is not None else None
            try:
                self.recorder(
                    "start",
                    call_id=call_id,
                    requested_model=request.requested_model,
                    request_hash=request.request_hash,
                    **(
                        {"credential_fingerprint": credential_fingerprint}
                        if credential_fingerprint
                        else {}
                    ),
                    **({"budget_snapshot": snapshot} if policy is not None else {}),
                    **(
                        {"request_ordinal": request.request_ordinal}
                        if request.request_ordinal is not None
                        else {}
                    ),
                )
                return
            except ProviderCounterPending as error:
                if policy is None or attempt == len(COUNTER_RECHECK_DELAYS):
                    raise_checkpoint_pending(error)
                time.sleep(COUNTER_RECHECK_DELAYS[attempt])

    def settle(self, *, call_id, usage, checkpoint=None):
        observation = legacy_observation(usage)
        if self.recorder is not None:
            self.recorder(
                "settle",
                call_id=call_id,
                observation=observation,
                **({"checkpoint": checkpoint} if checkpoint is not None else {}),
            )


@dataclass
class OpenRouterObservation:
    observation: RequestObservation

    def response(self, data, *, outcome, checkpoint=None):
        self.observation.response(
            normalize_usage(data, outcome=outcome), checkpoint=checkpoint
        )


@contextmanager
def openrouter_request(
    payload, *, credential_fingerprint=None, read_budget=None, request_ordinal=None
):
    request = ModelRequest(
        provider="openrouter",
        unit="openrouter_credits",
        requested_model=payload.get("model"),
        request_hash=hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        request_ordinal=request_ordinal,
    )
    with model_request(
        request, credential_fingerprint=credential_fingerprint, read_budget=read_budget
    ) as call:
        yield OpenRouterObservation(call)

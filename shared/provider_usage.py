"""Compatibility entry points for the original OpenRouter accounting slice.

New transports use shared.llm.accounting and normalized domain observations.
Provider parsing, key-counter retries and legacy serialization live in the adapter.
"""

from contextlib import contextmanager
import time  # Compatibility for existing injected recheck clocks.

from shared.llm.accounting import observe_model_usage, require_budget_provider
from shared.llm.openrouter_accounting import (
    COUNTER_RECHECK_DELAYS,
    LegacyOpenRouterAccounting,
    openrouter_observation,
    openrouter_request,
)


@contextmanager
def observe_provider_usage(
    recorder, *, budget_policy_reader=None, budget_enrolled=False
):
    with observe_model_usage(
        LegacyOpenRouterAccounting(recorder, budget_policy_reader, budget_enrolled)
    ):
        yield


__all__ = [
    "COUNTER_RECHECK_DELAYS",
    "observe_provider_usage",
    "openrouter_observation",
    "openrouter_request",
    "require_budget_provider",
    "time",
]

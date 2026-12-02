"""Closed, non-secret research diagnostics for replay and operator failures."""

from domain.workflow.provider_errors import (
    ProviderBudgetBlocked,
    ProviderAccountingPending,
    ProviderCounterMismatch,
    ProviderCounterPending,
    ProviderMetadataUnavailable,
    ProviderSessionUnavailable,
)

_CODES = {
    ProviderAccountingPending: "provider_accounting_pending",
    ProviderBudgetBlocked: "provider_budget_blocked",
    ProviderCounterMismatch: "provider_counter_mismatch",
    ProviderCounterPending: "provider_counter_pending",
    ProviderMetadataUnavailable: "provider_metadata_unavailable",
    ProviderSessionUnavailable: "provider_session_unavailable",
}
_ALLOWED = frozenset(_CODES.values()) | {
    "research_dependency_failed",
    "model_request_failed",
}


def failure_details(error, *, stage):
    return {"stage": stage, "code": _CODES.get(type(error), "model_request_failed")}


class ResearchFailure(ValueError):
    def __init__(self, details=None):
        details = details if type(details) is dict else {}
        self.stage = details.get("stage")
        self.code = details.get("code")
        if type(self.stage) is not str or self.stage not in {
            "model_request",
            "confidence_request",
            "research",
        }:
            self.stage = "research"
        if type(self.code) is not str or self.code not in _ALLOWED:
            self.code = "research_dependency_failed"
        super().__init__(
            f"Research failed at {self.stage} ({self.code}); retrieval evidence is unavailable."
        )

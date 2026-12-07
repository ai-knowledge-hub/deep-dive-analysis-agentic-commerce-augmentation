"""Provider-neutral request scope. Paid transport is never retried here."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Iterator
import uuid

from domain.workflow.model_usage import ModelRequest, ModelUsage, ModelUsageSink


_sink: ContextVar[ModelUsageSink | None] = ContextVar("model_usage_sink", default=None)


@contextmanager
def observe_model_usage(sink: ModelUsageSink | None):
    token = _sink.set(sink)
    try:
        yield
    finally:
        _sink.reset(token)


def require_budget_provider(provider):
    sink = _sink.get()
    if sink is not None:
        sink.require_provider(provider)


@dataclass
class RequestObservation:
    request: ModelRequest
    sink: ModelUsageSink | None
    call_id: str
    settled: bool = False

    def response(self, usage: ModelUsage, *, checkpoint=None):
        if type(usage) is not ModelUsage:
            raise ValueError("A normalized model usage observation is required")
        if usage.provider != self.request.provider or usage.unit != self.request.unit:
            raise ValueError("Usage does not match the admitted provider and unit")
        if self.settled:
            raise ValueError("Model request is already settled")
        if self.sink is not None:
            capabilities = self.sink.capabilities
            if (
                usage.amount_basis == "reported" and not capabilities.reported_charges
            ) or (
                usage.amount_basis == "estimated" and not capabilities.estimated_charges
            ):
                raise ValueError("The adapter does not support this cost evidence")
        # A failed settlement must remain durably unknown, never overwritten.
        self.settled = True
        if self.sink is not None:
            self.sink.settle(
                call_id=self.call_id,
                usage=usage,
                **({"checkpoint": checkpoint} if checkpoint is not None else {}),
            )


@contextmanager
def model_request(
    request: ModelRequest,
    *,
    credential_fingerprint=None,
    read_budget=None,
) -> Iterator[RequestObservation]:
    sink = _sink.get()
    call = RequestObservation(request, sink, str(uuid.uuid4()))
    if sink is not None:
        sink.require_provider(request.provider)
        if (
            sink.capabilities.provider != request.provider
            or sink.capabilities.unit != request.unit
        ):
            raise ValueError(
                "Accounting capabilities do not cover this provider and unit"
            )
        sink.admit(
            request,
            call_id=call.call_id,
            credential_fingerprint=credential_fingerprint,
            read_budget=read_budget,
        )
    try:
        yield call
    except Exception:
        if not call.settled:
            call.response(ModelUsage(request.provider, request.unit, "request_failed"))
        raise
    else:
        if not call.settled:
            call.response(
                ModelUsage(request.provider, request.unit, "usage_unavailable")
            )

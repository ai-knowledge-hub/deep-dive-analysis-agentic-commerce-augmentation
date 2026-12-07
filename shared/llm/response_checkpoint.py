"""Request-order replay inside one exact approved effect; no cross-run cache."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import hashlib
import json

from domain.workflow.provider_errors import ProviderCheckpointPending


_scope = ContextVar("provider_response_checkpoint", default=None)


@dataclass
class ResponseCheckpoint:
    lookup: object
    guard: object = None
    ordinal: int = -1
    research_context_version: int = 1
    research_context_hash: str | None = None

    def pin_research_context(self, context):
        digest = hashlib.sha256(context.encode()).hexdigest()
        if self.research_context_hash not in (None, digest):
            raise ValueError("Research context changed within the checkpointed effect")
        self.research_context_hash = digest

    def next(self, payload):
        self.ordinal += 1
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        return self.ordinal, self.lookup(
            ordinal=self.ordinal, request_hash=digest, model=payload["model"]
        )


@contextmanager
def checkpoint_responses(lookup=None, guard=None, *, research_context_version=1):
    token = _scope.set(
        ResponseCheckpoint(
            lookup, guard, research_context_version=research_context_version
        )
        if lookup
        else None
    )
    try:
        yield
    finally:
        _scope.reset(token)


def response_checkpoint():
    return _scope.get()


def checkpoint_guard():
    scope = _scope.get()
    return scope.guard if scope else None


def raise_checkpoint_pending(error):
    if _scope.get() is not None:
        raise ProviderCheckpointPending() from error
    raise error

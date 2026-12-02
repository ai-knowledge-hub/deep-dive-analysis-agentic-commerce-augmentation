"""Request-local credential access; never change settings or cached clients."""

from contextlib import contextmanager
from contextvars import ContextVar


_resolver = ContextVar("session_llm_credentials", default=None)


def session_credentials():
    resolve = _resolver.get()
    return resolve() if resolve is not None else None


def session_provider_active():
    return _resolver.get() is not None


@contextmanager
def session_provider_scope(resolve):
    token = _resolver.set(resolve)
    try:
        yield
    finally:
        _resolver.reset(token)

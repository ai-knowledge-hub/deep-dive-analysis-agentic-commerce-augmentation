"""Bind provider-neutral accounting to the exact already-authorized effect."""

from contextlib import contextmanager

from shared.llm.accounting import observe_model_usage


@contextmanager
def observe_authorized_requests(*, deps, authorization, lock_token):
    sink = None
    store = deps.provider_usage
    if store is not None and authorization is not None:
        adapter = deps.provider_accounting
        if adapter is None:
            raise ValueError("Governed provider accounting is unavailable")
        sink = adapter.bind(
            store=store,
            scope={
                "tenant_id": authorization.binding.tenant_id,
                "workflow_id": authorization.binding.workflow_id,
                "action_id": authorization.binding.action_id,
                "execution_id": authorization.execution_id,
            },
            lock_token=lock_token,
        )
    # Clear enclosing scopes for legacy/non-governed work, including on failure.
    with observe_model_usage(sink):
        yield

"""Bind provider-neutral accounting to the exact already-authorized effect."""

from contextlib import contextmanager

from shared.llm.accounting import observe_model_usage
from shared.llm.response_checkpoint import checkpoint_responses, response_checkpoint


@contextmanager
def observe_authorized_requests(*, deps, authorization, lock_token, checkpointed=False):
    sink = None
    lookup = None
    guard = None
    context_version = 2
    store = deps.provider_usage
    if store is not None and authorization is not None:
        adapter = deps.provider_accounting
        if adapter is None:
            raise ValueError("Governed provider accounting is unavailable")
        scope = {
            "tenant_id": authorization.binding.tenant_id,
            "workflow_id": authorization.binding.workflow_id,
            "action_id": authorization.binding.action_id,
            "execution_id": authorization.execution_id,
        }
        if checkpointed:
            context_version = store.checkpoint_context_version(**scope)
            opened = False

            def lookup(**request):
                nonlocal opened
                if not opened:
                    store.open_checkpoint(
                        **scope,
                        lock_token=lock_token,
                        context_version=context_version,
                        expected_context_hash=response_checkpoint().research_context_hash,
                    )
                    opened = True
                return store.read_checkpoint_response(
                    **scope, lock_token=lock_token, **request
                )

            def guard():
                store.guard_checkpoint(**scope, lock_token=lock_token)

        sink = adapter.bind(
            store=store,
            scope=scope,
            lock_token=lock_token,
        )
    # Clear enclosing scopes for legacy/non-governed work, including on failure.
    with (
        observe_model_usage(sink),
        checkpoint_responses(lookup, guard, research_context_version=context_version),
    ):
        yield

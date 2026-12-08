"""Bind ephemeral model access to immutable human-reviewed run configuration."""

from contextlib import contextmanager

from domain.workflow.provider_connection import validate_provider_binding
from shared.llm.session_scope import session_provider_scope


def _accounting(deps):
    if deps.provider_accounting is None:
        raise ValueError("Provider accounting is unavailable; budget setup is blocked")
    return deps.provider_accounting


def _credentials(deps, *, tenant_id, principal_id, binding):
    validate_provider_binding(binding)
    store = getattr(deps, "session_providers", None)
    if store is None:
        raise ValueError(
            "The reviewed session connection is unavailable in this worker process"
        )
    return store.credentials(
        tenant_id=tenant_id, principal_id=principal_id, binding=binding
    )


def validate_reviewed_connection(deps, *, tenant_id, principal_id, binding):
    if binding is not None:
        _credentials(
            deps, tenant_id=tenant_id, principal_id=principal_id, binding=binding
        )
        # A connection's dedicated key may enroll only one fresh run. Reject
        # subsequent proposals before creating another permanently blocked run.
        deps.provider_usage.require_unenrolled_key(
            credential_fingerprint=binding["credential_fingerprint"],
        )
    return binding


def run_provider_binding(deps, run, *, original=False, allow_expired=False):
    binding = (run.get("objective") or {}).get("provider_connection")
    reader = getattr(
        getattr(deps, "operator_workspace", None), "get_creation_for_run", None
    )
    creation = reader(run_id=run["id"], tenant_id=run["client_id"]) if reader else None
    reviewed = (
        (((creation or {}).get("proposal") or {}).get("preflight") or {})
        .get("parameters", {})
        .get("objective", {})
        .get("provider_connection")
    )
    if binding != reviewed:
        raise ValueError(
            "Run provider configuration differs from the immutable creation decision"
        )
    if binding is not None:
        validate_provider_binding(binding)
        grant = (
            None
            if original
            else deps.provider_usage.get_recovery_grant(
                tenant_id=run["client_id"],
                workflow_id=run["id"],
                active=not allow_expired,
            )
        )
        if grant is not None:
            replacement = grant["binding"]
            validate_provider_binding(replacement)
            if (
                replacement["model"] != binding["model"]
                or replacement["provider"] != binding["provider"]
            ):
                raise ValueError(
                    "Recovery cannot change the reviewed provider or model"
                )
            return replacement
    return binding


def ensure_provider_enrolled(deps, run):
    binding = run_provider_binding(deps, run)
    if binding is None:
        return None
    adapter = _accounting(deps)
    existing = adapter.get_enrollment(
        store=deps.provider_usage,
        tenant_id=run["client_id"],
        workflow_id=run["id"],
        binding=binding,
    )
    if existing:
        return existing
    credentials = _credentials(
        deps,
        tenant_id=run["client_id"],
        principal_id=run["principal_id"],
        binding=binding,
    )
    if any(
        action["status"] != "proposed"
        for action in deps.agent_actions.list_agent_actions(agent_run_id=run["id"])
    ):
        raise ValueError(
            "Finish budget setup before approving actions; this run now needs a fresh connection and run"
        )
    return adapter.enroll(
        store=deps.provider_usage,
        tenant_id=run["client_id"],
        workflow_id=run["id"],
        binding=binding,
        credentials=credentials,
    )


def require_run_provider(deps, run):
    binding = run_provider_binding(deps, run)
    if binding is None:
        return None
    _credentials(
        deps,
        tenant_id=run["client_id"],
        principal_id=run["principal_id"],
        binding=binding,
    )
    declaration = _accounting(deps).get_enrollment(
        store=deps.provider_usage,
        tenant_id=run["client_id"],
        workflow_id=run["id"],
        binding=binding,
    )
    if declaration is None:
        raise ValueError(
            "The session run needs its reviewed provider budget before execution"
        )
    return binding


@contextmanager
def run_provider_scope(deps, run):
    binding = require_run_provider(deps, run)

    def resolve():
        return _credentials(
            deps,
            tenant_id=run["client_id"],
            principal_id=run["principal_id"],
            binding=binding,
        )

    with session_provider_scope(resolve if binding is not None else None):
        yield

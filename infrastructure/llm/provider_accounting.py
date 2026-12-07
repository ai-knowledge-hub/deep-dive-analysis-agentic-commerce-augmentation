"""Composition adapter for the installed legacy OpenRouter budget/ledger codec."""

from shared.llm.openrouter_accounting import LegacyOpenRouterAccounting
from shared.llm.openrouter_budget import read_key_budget
from domain.workflow.provider_budget import policy_credit_only


class OpenRouterAccountingAdapter:
    def read_budget_evidence(self, *, credentials):
        return read_key_budget(credentials["api_key"])

    def get_enrollment(self, *, store, tenant_id, workflow_id, binding):
        if binding["provider"] != "openrouter":
            raise ValueError("This accounting adapter cannot verify another provider")
        declaration = store.get_budget_policy(
            tenant_id=tenant_id,
            workflow_id=workflow_id,
            credential_fingerprint=binding["credential_fingerprint"],
        )
        if declaration is not None and (
            not policy_credit_only(declaration)
            or declaration["credential_fingerprint"]
            != binding["credential_fingerprint"]
            or declaration["ceiling"] != binding["ceiling"]
        ):
            raise ValueError("Provider budget does not match the reviewed connection")
        return declaration

    def bind(self, *, store, scope, lock_token):
        scope = dict(scope)

        def record(operation, **request):
            if operation == "start":
                store.start_request(**scope, lock_token=lock_token, **request)
            else:
                store.settle_request(**scope, **request)

        declaration = store.get_budget_declaration(
            tenant_id=scope["tenant_id"], workflow_id=scope["workflow_id"]
        )

        def policy(fingerprint):
            return store.get_budget_policy(
                tenant_id=scope["tenant_id"],
                workflow_id=scope["workflow_id"],
                credential_fingerprint=fingerprint,
            )

        return LegacyOpenRouterAccounting(record, policy, declaration is not None)

    def enroll(self, *, store, tenant_id, workflow_id, binding, credentials):
        if binding["provider"] != "openrouter":
            raise ValueError("This accounting adapter cannot enroll another provider")
        return store.declare_budget(
            tenant_id=tenant_id,
            workflow_id=workflow_id,
            ceiling=binding["ceiling"],
            snapshot=read_key_budget(credentials["api_key"]),
            credit_only=True,
        )

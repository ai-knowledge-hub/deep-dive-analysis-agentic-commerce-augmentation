"""Shared immutable budget checks for checkpoint and between-action access renewal."""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN

from domain.workflow.provider_budget import (
    declaration_credit_only,
    instant,
    require_key,
    verify_charges,
)
from infrastructure.db.core.connection import get_connection
from infrastructure.db.core.transactions import JoinedTransaction
from infrastructure.db.agent.checkpoint_scope import encoded
import infrastructure.db.agent.provider_budget as budget
import infrastructure.db.agent.provider_recovery_grants as grants


def transaction(name):
    conn = get_connection()
    if conn.in_transaction:
        raise ValueError(
            "Recovery decisions require an independently durable transaction"
        )
    return conn, JoinedTransaction(conn, name)


def recorded_funding_usage(conn, *, tenant_id, workflow_id, ceiling):
    usage = budget._recorded_usage(conn, tenant_id=tenant_id, workflow_id=workflow_id)
    if usage["total_request_count"]:
        verify_charges(usage, ceiling=ceiling, provider_usage=usage["observed_charge"])
        return usage, usage["observed_charge"]
    # The scoped, complete ledger contains no dispatches. This is not a seal
    # or a claim that an unobserved provider account has zero total usage.
    return usage, "0"


def review_funding(conn, *, tenant_id, workflow_id, binding, snapshot):
    declaration = budget.get_declaration(tenant_id=tenant_id, workflow_id=workflow_id)
    if not declaration or not declaration_credit_only(declaration):
        raise ValueError("Recovery requires an existing credit-only budget")
    if conn.execute(
        "SELECT 1 FROM provider_budget_outcomes WHERE workflow_id=?", (workflow_id,)
    ).fetchone():
        raise ValueError("Sealed budget cannot be recovered")
    prior = grants.latest(
        conn, tenant_id=tenant_id, workflow_id=workflow_id, active=False
    )
    old_binding = (
        prior["binding"]
        if prior
        else {
            "credential_fingerprint": declaration["credential_fingerprint"],
            "ceiling": declaration["ceiling"],
        }
    )
    usage, recorded_charge = recorded_funding_usage(
        conn,
        tenant_id=tenant_id,
        workflow_id=workflow_id,
        ceiling=declaration["ceiling"],
    )
    remaining = Decimal(declaration["ceiling"]) - Decimal(recorded_charge)
    same_key = (
        binding["credential_fingerprint"] == old_binding["credential_fingerprint"]
    )
    if not same_key:
        # Never fund two live keys for the same remaining work. Erasure of the
        # local reference is not proof of provider revocation.
        old_evidence = (
            prior["key_evidence"] if prior else declaration["initial_key_evidence"]
        )
        if old_evidence["expires_at"] is None or instant(
            old_evidence["expires_at"]
        ) > datetime.now(timezone.utc):
            raise ValueError(
                "Wait for the previous provider key to expire before replacing it"
            )
        budget.require_unenrolled_key(
            credential_fingerprint=binding["credential_fingerprint"]
        )
        if conn.execute(
            "SELECT 1 FROM provider_usage_requests WHERE credential_fingerprint=?",
            (binding["credential_fingerprint"],),
        ).fetchone():
            raise ValueError("Replacement provider key must be unused")
        maximum = remaining.quantize(Decimal("0.01"), rounding=ROUND_DOWN)
        if Decimal(binding["ceiling"]) > maximum or maximum <= 0:
            raise ValueError(
                f"Reconnect with a credit cap at most {maximum}; the original budget is not reset"
            )
    elif binding["ceiling"] != old_binding["ceiling"]:
        raise ValueError("Recovery cannot widen the existing key ceiling")
    if snapshot["credential_fingerprint"] != binding["credential_fingerprint"]:
        raise ValueError("Recovery key evidence does not match the selected connection")
    require_key(
        snapshot,
        ceiling=binding["ceiling"],
        unused=not same_key,
        dispatch=True,
        credit_only=True,
    )
    if same_key:
        policy = {
            "contract": "provider-budget-recovery-policy.v1",
            "tenant_id": tenant_id,
            "workflow_id": workflow_id,
            "ceiling": binding["ceiling"],
            "original_ceiling": declaration["ceiling"],
            "credential_fingerprint": binding["credential_fingerprint"],
        }
        budget.verify_policy_usage(conn, policy=policy, snapshot=snapshot)
    return {
        "original_ceiling": declaration["ceiling"],
        "recorded_charge": recorded_charge,
        "remaining_credits": str(remaining),
        "usage_hash": encoded(usage)[1],
        "declaration_hash": encoded(declaration)[1],
        "replaces_key": not same_key,
        "previous_grant_id": prior["grant_id"] if prior else None,
        "key_terms": {k: v for k, v in snapshot.items() if k != "observed_at"},
    }

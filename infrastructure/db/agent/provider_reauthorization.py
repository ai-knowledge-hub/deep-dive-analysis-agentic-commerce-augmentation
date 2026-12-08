"""Prepare and confirm bounded human recovery without invoking a model."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_DOWN
import json
import uuid

from domain.workflow.provider_budget import (
    declaration_credit_only,
    instant,
    require_key,
    verify_charges,
)
from domain.workflow.provider_errors import ProviderCheckpointPending
from infrastructure.db.core.connection import get_connection
from infrastructure.db.core.transactions import JoinedTransaction
from infrastructure.db.agent.checkpoint_scope import encoded, require_scope
import infrastructure.db.agent.provider_budget as budget
import infrastructure.db.agent.provider_checkpoints as checkpoints
import infrastructure.db.agent.provider_recovery_grants as grants


def get_recovery_grant(*, tenant_id, workflow_id, active=True):
    return grants.latest(
        get_connection(), tenant_id=tenant_id, workflow_id=workflow_id, active=active
    )


def _transaction(name):
    conn = get_connection()
    if conn.in_transaction:
        raise ValueError(
            "Recovery decisions require an independently durable transaction"
        )
    return conn, JoinedTransaction(conn, name)


def _receipt(grant):
    return {
        k: grant[k] for k in ("grant_id", "expires_at", "action_expires_at", "binding")
    } | {"reauthorized": True}


def _proof(conn, *, tenant_id, workflow_id, action_id, principal_id):
    state = checkpoints.checkpoint_state(
        tenant_id=tenant_id,
        workflow_id=workflow_id,
        action_id=action_id,
        review_only=True,
    )
    # Availability is a presentation claim, not part of the immutable frontier.
    state.pop("authorization_required", None)

    if not state.get("available"):
        raise ValueError("No complete saved response frontier is recoverable")
    run, action, effect, _ = require_scope(
        conn,
        tenant_id=tenant_id,
        workflow_id=workflow_id,
        action_id=action_id,
        execution_id=state["execution_id"],
        paused=True,
        review_only=True,
    )
    if run["principal_id"] != principal_id or run["lock_token"]:
        raise ValueError("Only the creating human may review a quiescent saved action")
    head = conn.execute(
        "SELECT anchors_json FROM agent_events WHERE agent_run_id=? ORDER BY rowid DESC LIMIT 1",
        (workflow_id,),
    ).fetchone()
    if (
        run["error_text"] != str(ProviderCheckpointPending())
        or not head
        or json.loads(head[0]).get("checkpoint_digest") != state["checkpoint_digest"]
    ):
        raise ValueError("Unrelated run changes block checkpoint reauthorization")
    # The cancellation proof also rejects unrelated/partial retrieval writes.
    if (
        checkpoints.abandonment_state(
            tenant_id=tenant_id, workflow_id=workflow_id, action_id=action_id
        )
        is None
    ):
        raise ValueError("Recovery requires a quiescent checkpoint")
    if conn.execute(
        "SELECT 1 FROM approval_effect_executions WHERE workflow_id=? AND status IN ('started','uncertain') AND execution_id!=?",
        (workflow_id, state["execution_id"]),
    ).fetchone():
        raise ValueError("Unrelated in-flight effects block recovery")
    if conn.execute(
        "SELECT 1 FROM agent_actions WHERE agent_run_id=? AND status='executing' AND id!=?",
        (workflow_id, action_id),
    ).fetchone():
        raise ValueError("Unrelated executing actions block recovery")
    return state, run, action, effect


def recorded_funding_usage(conn, *, tenant_id, workflow_id, ceiling):
    usage = budget._recorded_usage(conn, tenant_id=tenant_id, workflow_id=workflow_id)
    if usage["total_request_count"]:
        verify_charges(usage, ceiling=ceiling, provider_usage=usage["observed_charge"])
        return usage, usage["observed_charge"]
    # The scoped, complete ledger contains no dispatches. This is not a seal
    # or a claim that an unobserved provider account has zero total usage.
    return usage, "0"


def _funding(conn, *, tenant_id, workflow_id, binding, snapshot):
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


def _review(conn, *, binding, snapshot, principal_id, authorize, **scope):
    state, run, action, effect = _proof(conn, principal_id=principal_id, **scope)
    authorization = authorize(run, action, effect)
    if (
        authorization.envelope_digest != effect["approval_envelope_digest"]
        or authorization.authorization_source_digest
        != effect["authorization_source_digest"]
    ):
        raise ValueError("Original exact authorization changed")
    head = conn.execute(
        "SELECT id FROM agent_events WHERE agent_run_id=? ORDER BY rowid DESC LIMIT 1",
        (scope["workflow_id"],),
    ).fetchone()
    return {
        **scope,
        "principal_id": principal_id,
        "binding": binding,
        "checkpoint": state,
        "funding": _funding(
            conn,
            binding=binding,
            snapshot=snapshot,
            **{k: scope[k] for k in ("tenant_id", "workflow_id")},
        ),
        "authorization_snapshot_digest": effect["authorization_snapshot_digest"],
        "authorization_source_digest": effect["authorization_source_digest"],
        "approval_envelope_digest": effect["approval_envelope_digest"],
        "capability_contract_hash": encoded(authorization.capability_contract_json)[1],
        "event_head": head[0] if head else None,
    }


def prepare_reauthorization(*, binding, snapshot, principal_id, authorize, **scope):
    conn, transaction = _transaction("provider_recovery_prepare")
    try:
        value = _review(
            conn,
            binding=binding,
            snapshot=snapshot,
            principal_id=principal_id,
            authorize=authorize,
            **scope,
        )
        if (
            conn.execute(
                "SELECT count(*) FROM provider_recovery_proposals WHERE workflow_id=?",
                (scope["workflow_id"],),
            ).fetchone()[0]
            >= 200
        ):
            raise ValueError("Recovery review limit reached")
        value.update(
            contract="provider-recovery-proposal.v1",
            proposal_id=str(uuid.uuid4()),
            expires_at=(datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
        )
        text, digest = encoded(value)
        conn.execute(
            "INSERT INTO provider_recovery_proposals VALUES (?,?,?,?,?)",
            (
                value["proposal_id"],
                scope["tenant_id"],
                scope["workflow_id"],
                text,
                digest,
            ),
        )
        transaction.commit()
        return {"proposal": value, "proposal_digest": digest}
    except Exception:
        transaction.rollback()
        raise


def confirm_reauthorization(
    *, proposal_id, proposal_digest, binding, snapshot, principal_id, authorize, **scope
):
    conn, transaction = _transaction("provider_recovery_confirm")
    try:
        row = conn.execute(
            "SELECT * FROM provider_recovery_proposals WHERE proposal_id=? AND tenant_id=? AND workflow_id=?",
            (proposal_id, scope["tenant_id"], scope["workflow_id"]),
        ).fetchone()
        if row is None or row["proposal_hash"] != proposal_digest:
            raise ValueError("Exact recovery proposal is required")
        proposal = grants.decode(row["proposal_json"], proposal_digest)
        existing = grants.latest(
            conn,
            tenant_id=scope["tenant_id"],
            workflow_id=scope["workflow_id"],
            active=False,
        )
        if existing and existing["grant_id"] == proposal_id:
            state, run, action, effect = _proof(
                conn, principal_id=principal_id, **scope
            )
            active = grants.require_effect(
                conn,
                tenant_id=scope["tenant_id"],
                workflow_id=scope["workflow_id"],
                effect=effect,
            )
            if (
                active["binding"] != binding
                or active["principal_id"] != principal_id
                or active["checkpoint"] != state
            ):
                raise ValueError(
                    "Recovery confirmation no longer matches this saved action"
                )
            authorize(run, action, effect)
            _funding(
                conn,
                tenant_id=scope["tenant_id"],
                workflow_id=scope["workflow_id"],
                binding=binding,
                snapshot=snapshot,
            )
            transaction.commit()
            return _receipt(active)
        if instant(proposal["expires_at"]) <= datetime.now(timezone.utc):
            raise ValueError("Recovery proposal expired; prepare a fresh decision")
        current = _review(
            conn,
            binding=binding,
            snapshot=snapshot,
            principal_id=principal_id,
            authorize=authorize,
            **scope,
        )
        if current != {
            k: v
            for k, v in proposal.items()
            if k not in {"contract", "proposal_id", "expires_at"}
        }:
            raise ValueError("Recovery evidence changed; prepare a fresh decision")
        grant = {
            **current,
            "contract": "provider-recovery-grant.v1",
            "grant_id": proposal_id,
            "execution_id": current["checkpoint"]["execution_id"],
            "wait_id": current["checkpoint"]["wait_id"],
            "credential_fingerprint": binding["credential_fingerprint"],
            "key_evidence": snapshot,
            "confirmed_at": datetime.now(timezone.utc).isoformat(),
            "action_expires_at": (
                datetime.now(timezone.utc) + timedelta(minutes=30)
            ).isoformat(),
            "expires_at": min(
                datetime.now(timezone.utc) + timedelta(hours=1),
                instant(snapshot["expires_at"]),
            ).isoformat()
            if snapshot["expires_at"]
            else (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        }
        text, digest = encoded(grant)
        conn.execute(
            "INSERT INTO provider_recovery_grants VALUES (?,?,?,?,?,?,?,?,?)",
            (
                proposal_id,
                scope["tenant_id"],
                scope["workflow_id"],
                grant["execution_id"],
                grant["wait_id"],
                binding["credential_fingerprint"],
                grant["expires_at"],
                text,
                digest,
            ),
        )
        run = {"id": scope["workflow_id"], "principal_id": principal_id}
        checkpoints._event(
            conn,
            run,
            scope["action_id"],
            "run_paused",
            "paused",
            grant["wait_id"],
            current["checkpoint"]["checkpoint_digest"],
            grant_id=proposal_id,
        )
        transaction.commit()
        return _receipt(grant)
    except Exception:
        transaction.rollback()
        raise

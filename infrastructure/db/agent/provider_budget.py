"""Immutable, opt-in OpenRouter budget acceptance evidence."""

from datetime import datetime, timezone
import hashlib
import json
import uuid

from domain.workflow.provider_budget import (
    CREDIT_ONLY_POLICY,
    credit_ceiling,
    declaration_credit_only,
    instant,
    policy_credit_only,
    require_key,
    validate_snapshot,
    verify_charges,
)
from domain.workflow.provider_usage import summarize_charges, validate_observation
from infrastructure.db.core.connection import get_connection
from infrastructure.db.core.transactions import JoinedTransaction
import infrastructure.db.agent.provider_recovery_grants as recovery_grants

MAX_BUDGET_REQUESTS = 1000


def _now():
    return datetime.now(timezone.utc).isoformat()


def _encoded(value):
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return text, hashlib.sha256(text.encode()).hexdigest()


def _decoded(text, digest):
    if hashlib.sha256(text.encode()).hexdigest() != digest:
        raise ValueError("Provider budget evidence integrity failed")
    return json.loads(text)


def _transaction():
    conn = get_connection()
    if conn.in_transaction:
        raise ValueError(
            "Provider budget evidence requires an independently durable transaction"
        )
    return conn, JoinedTransaction(conn, "provider_budget")


def get_declaration(*, tenant_id, workflow_id):
    conn = get_connection()
    if not conn.execute(
        "SELECT 1 FROM agent_runs WHERE id=? AND client_id=?", (workflow_id, tenant_id)
    ).fetchone():
        raise LookupError("Agent run not found")
    row = conn.execute(
        "SELECT * FROM provider_budget_declarations WHERE tenant_id=? AND workflow_id=?",
        (tenant_id, workflow_id),
    ).fetchone()
    if row is None:
        return None
    declaration = _decoded(row["declaration_json"], row["declaration_hash"])
    credit_only = declaration_credit_only(declaration)
    if (
        declaration["tenant_id"] != row["tenant_id"]
        or declaration["workflow_id"] != row["workflow_id"]
        or declaration["ceiling"] != row["ceiling"]
        or declaration["credential_fingerprint"] != row["credential_fingerprint"]
        or declaration["initial_key_evidence"]["credential_fingerprint"]
        != row["credential_fingerprint"]
        or declaration["declared_at"] != row["declared_at"]
        or declaration["ceiling"] != credit_ceiling(declaration["ceiling"])
        or declaration["unit"] != "openrouter_credits"
        or declaration["coverage"] != "instrumented_openrouter_requests_only"
        or declaration["hard_spend_cap_certified"] is not False
    ):
        raise ValueError("Provider budget declaration scope failed")
    require_key(
        declaration["initial_key_evidence"],
        ceiling=declaration["ceiling"],
        unused=True,
        now=instant(declaration["declared_at"]),
        credit_only=credit_only,
    )
    return declaration


def declare_budget(*, tenant_id, workflow_id, ceiling, snapshot, credit_only=False):
    if type(credit_only) is not bool:
        raise ValueError("Provider budget policy must be explicit")
    ceiling = credit_ceiling(ceiling)
    validate_snapshot(snapshot)
    declaration = {
        "contract": "provider-budget-declaration.v2"
        if credit_only
        else "provider-budget-declaration.v1",
        **(CREDIT_ONLY_POLICY if credit_only else {}),
        "tenant_id": tenant_id,
        "workflow_id": workflow_id,
        "ceiling": ceiling,
        "unit": "openrouter_credits",
        "credential_fingerprint": snapshot["credential_fingerprint"],
        "initial_key_evidence": snapshot,
        "declared_at": _now(),
        "coverage": "instrumented_openrouter_requests_only",
        "hard_spend_cap_certified": False,
    }
    conn, transaction = _transaction()
    try:
        existing = get_declaration(tenant_id=tenant_id, workflow_id=workflow_id)
        if existing is not None:
            if (
                existing["ceiling"] != ceiling
                or declaration_credit_only(existing) != credit_only
                or existing["credential_fingerprint"]
                != snapshot["credential_fingerprint"]
            ):
                raise ValueError(
                    "An immutable provider budget cannot be widened or rebound"
                )
            transaction.commit()
            return existing
        require_key(snapshot, ceiling=ceiling, unused=True, credit_only=credit_only)
        payload, digest = _encoded(declaration)
        conn.execute(
            """INSERT INTO provider_budget_declarations
               (workflow_id,tenant_id,credential_fingerprint,ceiling,declaration_json,declaration_hash,declared_at)
               VALUES (?,?,?,?,?,?,?)""",
            (
                workflow_id,
                tenant_id,
                snapshot["credential_fingerprint"],
                ceiling,
                payload,
                digest,
                declaration["declared_at"],
            ),
        )
        transaction.commit()
        return declaration
    except Exception:
        transaction.rollback()
        raise


def require_unenrolled_key(*, credential_fingerprint):
    if (
        get_connection()
        .execute(
            "SELECT 1 FROM provider_budget_declarations WHERE credential_fingerprint=? UNION ALL SELECT 1 FROM provider_recovery_grants WHERE credential_fingerprint=?",
            (credential_fingerprint, credential_fingerprint),
        )
        .fetchone()
    ):
        raise ValueError("Provider credential is reserved for another budget scope")


def get_policy(*, tenant_id, workflow_id, credential_fingerprint):
    declaration = get_declaration(tenant_id=tenant_id, workflow_id=workflow_id)
    if declaration is None:
        require_unenrolled_key(credential_fingerprint=credential_fingerprint)
    if declaration is not None:
        grant = recovery_grants.latest(
            get_connection(), tenant_id=tenant_id, workflow_id=workflow_id
        )
        expected = grant["binding"] if grant else declaration
        if expected["credential_fingerprint"] != credential_fingerprint:
            raise ValueError(
                "Provider credential does not match the predeclared budget"
            )
        if (
            get_connection()
            .execute(
                "SELECT 1 FROM provider_budget_outcomes WHERE workflow_id=?",
                (workflow_id,),
            )
            .fetchone()
        ):
            raise ValueError("Provider budget evidence is sealed")
        if grant:
            return {
                "contract": "provider-budget-recovery-policy.v1",
                **CREDIT_ONLY_POLICY,
                "tenant_id": tenant_id,
                "workflow_id": workflow_id,
                "credential_fingerprint": credential_fingerprint,
                "ceiling": grant["binding"]["ceiling"],
                "original_ceiling": declaration["ceiling"],
                "grant_id": grant["grant_id"],
            }
    return declaration


def verify_policy_usage(conn, *, policy, snapshot):
    """Reconcile each key's native counter and retain the original aggregate cap."""
    scope = {k: policy[k] for k in ("tenant_id", "workflow_id")}
    usage = _recorded_usage(conn, **scope)
    recovered = policy["contract"] == "provider-budget-recovery-policy.v1"
    if usage["total_request_count"]:
        verify_charges(
            usage,
            ceiling=policy.get("original_ceiling", policy["ceiling"]),
            provider_usage=usage["observed_charge"] if recovered else snapshot["usage"],
        )
    if recovered:
        usage = _recorded_usage(
            conn, **scope, credential_fingerprint=policy["credential_fingerprint"]
        )
        if usage["total_request_count"]:
            verify_charges(
                usage, ceiling=policy["ceiling"], provider_usage=snapshot["usage"]
            )
    if not usage["total_request_count"] and snapshot["usage"] != "0":
        raise ValueError("Provider key has unaccounted usage before the first request")
    return usage


def prepare_request(
    conn, *, tenant_id, workflow_id, call_id, credential_fingerprint, snapshot
):
    declaration = get_policy(
        tenant_id=tenant_id,
        workflow_id=workflow_id,
        credential_fingerprint=credential_fingerprint,
    )
    if declaration is None:
        if snapshot is not None:
            raise ValueError("Provider budget snapshot has no declaration")
        return None
    if snapshot is None or snapshot["credential_fingerprint"] != credential_fingerprint:
        raise ValueError(
            "Same-credential provider budget evidence is required before dispatch"
        )
    require_key(
        snapshot,
        ceiling=declaration["ceiling"],
        dispatch=True,
        credit_only=policy_credit_only(declaration),
    )
    verify_policy_usage(conn, policy=declaration, snapshot=snapshot)
    prior = _recorded_usage(conn, tenant_id=tenant_id, workflow_id=workflow_id)
    if prior["total_request_count"] >= MAX_BUDGET_REQUESTS:
        raise ValueError("Provider budget bounded request limit has been reached")
    observation_id = str(uuid.uuid4())
    payload, digest = _encoded(snapshot)
    conn.execute(
        """INSERT INTO provider_budget_checks
           (observation_id,tenant_id,workflow_id,call_id,credential_fingerprint,snapshot_json,snapshot_hash,observed_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (
            observation_id,
            tenant_id,
            workflow_id,
            call_id,
            credential_fingerprint,
            payload,
            digest,
            snapshot["observed_at"],
        ),
    )
    return observation_id


def _recorded_usage(conn, *, tenant_id, workflow_id, credential_fingerprint=None):
    records = conn.execute(
        """SELECT request.*, observation.observation_json, observation.observation_hash
           FROM provider_usage_requests request
           LEFT JOIN provider_usage_observations observation ON observation.call_id=request.call_id
           WHERE request.tenant_id=? AND request.workflow_id=?
           AND (? IS NULL OR request.credential_fingerprint=?) ORDER BY request.call_id LIMIT ?""",
        (
            tenant_id,
            workflow_id,
            credential_fingerprint,
            credential_fingerprint,
            MAX_BUDGET_REQUESTS + 1,
        ),
    ).fetchall()
    if len(records) > MAX_BUDGET_REQUESTS:
        raise ValueError("Provider budget evidence exceeds its bounded audit limit")
    rows = []
    for row in records:
        observation = {"charge": None, "outcome": "pending"}
        if row["observation_json"]:
            observation = _decoded(row["observation_json"], row["observation_hash"])
            validate_observation(observation)
        rows.append({"call_id": row["call_id"], **observation})
    return summarize_charges(rows, total_count=len(records))


def _verify_membership(conn, declaration, usage):
    records = conn.execute(
        """SELECT request.call_id, request.credential_fingerprint, request.budget_observation_id,
                  evidence.call_id AS checked_call_id, evidence.tenant_id AS checked_tenant_id,
                  evidence.workflow_id AS checked_workflow_id, evidence.credential_fingerprint AS checked_fingerprint,
                  evidence.snapshot_json, evidence.snapshot_hash, evidence.observed_at
           FROM provider_usage_requests request
           LEFT JOIN provider_budget_checks evidence ON evidence.observation_id=request.budget_observation_id
           WHERE request.tenant_id=? AND request.workflow_id=? LIMIT ?""",
        (declaration["tenant_id"], declaration["workflow_id"], MAX_BUDGET_REQUESTS + 1),
    ).fetchall()
    if len(records) != usage["total_request_count"]:
        raise ValueError("Provider budget request membership is incomplete")
    for row in records:
        snapshot = (
            _decoded(row["snapshot_json"], row["snapshot_hash"])
            if row["snapshot_json"]
            else None
        )
        if (
            snapshot is None
            or snapshot["credential_fingerprint"]
            != declaration["credential_fingerprint"]
            or row["credential_fingerprint"] != declaration["credential_fingerprint"]
            or row["checked_fingerprint"] != declaration["credential_fingerprint"]
            or row["checked_call_id"] != row["call_id"]
            or row["checked_tenant_id"] != declaration["tenant_id"]
            or row["checked_workflow_id"] != declaration["workflow_id"]
            or row["observed_at"] != snapshot["observed_at"]
        ):
            raise ValueError("Provider request lacks its exact budget checkpoint")
        # Validate historical policy at capture time, not against today's clock.
        require_key(
            snapshot,
            ceiling=declaration["ceiling"],
            dispatch=True,
            now=instant(snapshot["observed_at"]),
            credit_only=declaration_credit_only(declaration),
        )


def seal_budget(*, tenant_id, workflow_id, snapshot):
    conn, transaction = _transaction()
    try:
        if recovery_grants.latest(
            conn, tenant_id=tenant_id, workflow_id=workflow_id, active=False
        ):
            raise ValueError(
                "Recovered runs retain per-request billing evidence; a single key counter cannot seal a multi-session budget"
            )
        declaration = get_declaration(tenant_id=tenant_id, workflow_id=workflow_id)
        if declaration is None:
            raise ValueError("A pre-execution provider budget declaration is required")
        if snapshot["credential_fingerprint"] != declaration["credential_fingerprint"]:
            raise ValueError("Provider credential does not match the declaration")
        existing = get_summary(tenant_id=tenant_id, workflow_id=workflow_id)
        if existing["outcome"] is not None:
            transaction.commit()
            return existing["outcome"]
        credit_only = declaration_credit_only(declaration)
        require_key(snapshot, ceiling=declaration["ceiling"], credit_only=credit_only)
        usage = _recorded_usage(conn, tenant_id=tenant_id, workflow_id=workflow_id)
        _verify_membership(conn, declaration, usage)
        outcome = {
            "contract": "provider-budget-outcome.v2"
            if credit_only
            else "provider-budget-outcome.v1",
            **(CREDIT_ONLY_POLICY if credit_only else {}),
            **verify_charges(
                usage, ceiling=declaration["ceiling"], provider_usage=snapshot["usage"]
            ),
            "tenant_id": tenant_id,
            "workflow_id": workflow_id,
            "declaration_hash": _encoded(declaration)[1],
            "usage_hash": _encoded(usage)[1],
            "final_key_evidence": snapshot,
            "sealed_at": _now(),
            "coverage": declaration["coverage"],
        }
        payload, digest = _encoded(outcome)
        conn.execute(
            "INSERT INTO provider_budget_outcomes (workflow_id,tenant_id,outcome_json,outcome_hash,sealed_at) VALUES (?,?,?,?,?)",
            (workflow_id, tenant_id, payload, digest, outcome["sealed_at"]),
        )
        transaction.commit()
        return outcome
    except Exception:
        transaction.rollback()
        raise


def get_summary(*, tenant_id, workflow_id):
    declaration = get_declaration(tenant_id=tenant_id, workflow_id=workflow_id)
    if declaration is None:
        return None
    row = (
        get_connection()
        .execute(
            "SELECT * FROM provider_budget_outcomes WHERE tenant_id=? AND workflow_id=?",
            (tenant_id, workflow_id),
        )
        .fetchone()
    )
    outcome = _decoded(row["outcome_json"], row["outcome_hash"]) if row else None
    credit_only = declaration_credit_only(declaration)
    if outcome is not None and (
        outcome["tenant_id"] != tenant_id
        or outcome["workflow_id"] != workflow_id
        or outcome["declaration_hash"] != _encoded(declaration)[1]
        or outcome["ceiling"] != declaration["ceiling"]
        or outcome["hard_spend_cap_certified"] is not False
        or outcome["phase2_exit_certified"] is not False
        or outcome["contract"]
        != (
            "provider-budget-outcome.v2"
            if credit_only
            else "provider-budget-outcome.v1"
        )
        or any(
            (type(outcome.get(field)) is not type(value) or outcome[field] != value)
            if credit_only
            else field in outcome
            for field, value in CREDIT_ONLY_POLICY.items()
        )
        or outcome["sealed_at"] != row["sealed_at"]
        or outcome["coverage"] != declaration["coverage"]
    ):
        raise ValueError("Provider budget outcome scope or integrity failed")
    if outcome is not None:
        final = outcome["final_key_evidence"]
        if final["credential_fingerprint"] != declaration["credential_fingerprint"]:
            raise ValueError("Provider budget outcome credential scope failed")
        require_key(
            final,
            ceiling=declaration["ceiling"],
            now=instant(outcome["sealed_at"]),
            credit_only=credit_only,
        )
        usage = _recorded_usage(
            get_connection(), tenant_id=tenant_id, workflow_id=workflow_id
        )
        _verify_membership(get_connection(), declaration, usage)
        expected = verify_charges(
            usage, ceiling=declaration["ceiling"], provider_usage=final["usage"]
        )
        if outcome["usage_hash"] != _encoded(usage)[1] or any(
            outcome[key] != value for key, value in expected.items()
        ):
            raise ValueError("Provider budget outcome no longer matches its evidence")
    return {
        "declaration": declaration,
        "outcome": outcome,
        "state": "sealed" if outcome else "declared",
        "hard_spend_cap_certified": False,
        "phase2_exit_certified": False,
    }

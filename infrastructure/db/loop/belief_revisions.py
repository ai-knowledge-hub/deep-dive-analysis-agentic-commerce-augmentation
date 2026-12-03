from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

from infrastructure.db.core.connection import get_connection
from infrastructure.db.core.json import from_json, to_json
from infrastructure.db.core.tenancy import ensure_client
from infrastructure.db.core.transactions import JoinedTransaction
from domain.evidence.beliefs import (
    ALGORITHM_VERSION,
    BeliefObservationConflict,
    bayesian_posterior,
    score_metadata,
)


def record_belief_observation(
    *,
    client_id,
    brand_id,
    product_id,
    hypothesis_key,
    observation_id,
    observation_hash,
    evidence_ref,
    initial_prior,
    calculate_scores,
    on_record=None,
) -> Dict[str, Any]:
    """Deduplicate and derive the next prior under the same SQLite write lock."""
    conn = get_connection()
    transaction = JoinedTransaction(conn, "belief_observation")
    try:
        _validate_scope(conn, client_id, brand_id, product_id)
        scope = (client_id, brand_id, product_id, hypothesis_key)
        existing = conn.execute(
            """SELECT * FROM belief_revisions WHERE client_id=? AND brand_id IS ?
               AND product_id IS ? AND hypothesis_key=? AND observation_id=?""",
            (*scope, observation_id),
        ).fetchone()
        if existing is not None:
            if existing["observation_hash"] != observation_hash:
                raise BeliefObservationConflict(
                    "Belief observation conflicts with recorded evidence"
                )
            result = _row(existing)
        else:
            likelihood, confidence = calculate_scores()
            previous = conn.execute(
                """SELECT * FROM belief_revisions WHERE client_id=? AND brand_id IS ?
                   AND product_id IS ? AND hypothesis_key=? AND algorithm_version=?
                   ORDER BY rowid DESC LIMIT 1""",
                (*scope, ALGORITHM_VERSION),
            ).fetchone()
            prior = (
                initial_prior
                if initial_prior is not None
                else (previous["posterior"] if previous else 0.5)
            )
            revision_id = str(uuid.uuid4())
            conn.execute(
                """INSERT INTO belief_revisions
                   (id,client_id,brand_id,product_id,hypothesis_key,prior,likelihood,
                    posterior,confidence,evidence_ref_json,observation_id,
                    observation_hash,algorithm_version,prior_revision_id)
                   VALUES (?,?,?,?,?,?,?,?,?,json(?),?,?,?,?)""",
                (
                    revision_id,
                    *scope,
                    prior,
                    likelihood,
                    bayesian_posterior(prior, likelihood),
                    confidence,
                    to_json(evidence_ref),
                    observation_id,
                    observation_hash,
                    ALGORITHM_VERSION,
                    previous["id"] if previous and initial_prior is None else None,
                ),
            )
            result = get_belief_revision(revision_id=revision_id)
            if on_record is not None:
                on_record(result)
        transaction.commit()
        return result
    except Exception:
        transaction.rollback()
        raise


def _validate_scope(conn, client_id, brand_id, product_id):
    if type(client_id) is not str or not client_id.strip():
        raise ValueError("Invalid belief scope")
    for value in (brand_id, product_id):
        if value is not None and (type(value) is not str or not value.strip()):
            raise ValueError("Invalid belief scope")
    if (
        brand_id is not None
        and not conn.execute(
            "SELECT 1 FROM brands WHERE id=? AND client_id=?",
            (brand_id, client_id),
        ).fetchone()
    ):
        raise ValueError("Brand does not belong to belief scope")
    if (
        product_id is not None
        and not conn.execute(
            """SELECT 1 FROM products p JOIN brands b ON b.id=p.brand_id
           WHERE p.id=? AND b.client_id=? AND (? IS NULL OR b.id=?)""",
            (product_id, client_id, brand_id, brand_id),
        ).fetchone()
    ):
        raise ValueError("Product does not belong to belief scope")
    ensure_client(client_id)


def create_belief_revision(
    *,
    client_id: str,
    brand_id: Optional[str] = None,
    product_id: Optional[str] = None,
    hypothesis_key: str,
    prior: float,
    likelihood: float,
    posterior: float,
    confidence: float,
    evidence_ref: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    revision_id = str(uuid.uuid4())
    ensure_client(client_id)
    conn = get_connection()
    conn.execute(
        """
        INSERT INTO belief_revisions (
            id,
            client_id,
            brand_id,
            product_id,
            hypothesis_key,
            prior,
            likelihood,
            posterior,
            confidence,
            evidence_ref_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, json(?))
        """,
        (
            revision_id,
            client_id,
            brand_id,
            product_id,
            hypothesis_key,
            prior,
            likelihood,
            posterior,
            confidence,
            to_json(evidence_ref) or to_json({}),
        ),
    )
    conn.commit()
    return get_belief_revision(revision_id=revision_id) or {}


def get_belief_revision(*, revision_id: str) -> Dict[str, Any] | None:
    row = (
        get_connection()
        .execute("SELECT * FROM belief_revisions WHERE id = ?", (revision_id,))
        .fetchone()
    )
    return _row(row) if row else None


def list_belief_revisions(
    *,
    client_id: str,
    brand_id: Optional[str] = None,
    product_id: Optional[str] = None,
    hypothesis_key: Optional[str] = None,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    ensure_client(client_id)
    conn = get_connection()
    filters = ["client_id = ?"]
    params: list[Any] = [client_id]
    if brand_id:
        filters.append("brand_id = ?")
        params.append(brand_id)
    if product_id:
        filters.append("product_id = ?")
        params.append(product_id)
    if hypothesis_key:
        filters.append("hypothesis_key = ?")
        params.append(hypothesis_key)
    where = f"WHERE {' AND '.join(filters)}"
    rows = conn.execute(
        f"""
        SELECT * FROM belief_revisions
        {where}
        ORDER BY created_at DESC, rowid DESC
        LIMIT ?
        """,
        (*params, limit),
    ).fetchall()
    return [_row(row) for row in rows]


def get_latest_belief_revision(
    *,
    client_id: str,
    brand_id: Optional[str] = None,
    product_id: Optional[str] = None,
    hypothesis_key: Optional[str] = None,
) -> Dict[str, Any] | None:
    revisions = list_belief_revisions(
        client_id=client_id,
        brand_id=brand_id,
        product_id=product_id,
        hypothesis_key=hypothesis_key,
        limit=1,
    )
    return revisions[0] if revisions else None


def _row(row) -> Dict[str, Any]:
    optional = dict(row)
    return {
        "id": row["id"],
        "client_id": row["client_id"],
        "brand_id": row["brand_id"],
        "product_id": row["product_id"],
        "hypothesis_key": row["hypothesis_key"],
        "prior": row["prior"],
        "likelihood": row["likelihood"],
        "posterior": row["posterior"],
        "confidence": row["confidence"],
        "evidence_ref": from_json(row["evidence_ref_json"], default={}),
        "created_at": row["created_at"],
        "observation_id": optional.get("observation_id"),
        "observation_hash": optional.get("observation_hash"),
        "prior_revision_id": optional.get("prior_revision_id"),
        **score_metadata(optional.get("algorithm_version")),
    }


__all__ = [
    "record_belief_observation",
    "create_belief_revision",
    "get_belief_revision",
    "list_belief_revisions",
    "get_latest_belief_revision",
]

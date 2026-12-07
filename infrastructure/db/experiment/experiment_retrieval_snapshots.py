from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

from infrastructure.db.core.connection import get_connection
from infrastructure.db.catalog.product_research_context import context_hash
from infrastructure.db.core.json import from_json, to_json
from infrastructure.db.core.transactions import JoinedTransaction


def commit_protocol(
    *,
    experiment_id,
    client_id,
    battery_id,
    snapshot_version,
    expected_queries,
    payloads,
    authorize=None,
    expected_research_context_hash=None,
):
    conn = get_connection()
    transaction = JoinedTransaction(conn, "freeze_protocol")
    try:
        if (
            expected_research_context_hash is not None
            and context_hash(conn, experiment_id=experiment_id, client_id=client_id)
            != expected_research_context_hash
        ):
            raise ValueError("Product research context changed before snapshot commit")
        experiment = conn.execute(
            "SELECT * FROM experiments WHERE id=? AND client_id=? AND battery_id=?",
            (experiment_id, client_id, battery_id),
        ).fetchone()
        queries = [
            tuple(row)
            for row in conn.execute(
                "SELECT id,query_text FROM query_battery_queries WHERE battery_id=? AND enabled=1 ORDER BY created_at,rowid",
                (battery_id,),
            )
        ]
        if (
            experiment is None
            or experiment["protocol_snapshot_version"]
            or queries != expected_queries
            or [q for q, _ in payloads] != [q for q, _ in queries]
            or conn.execute(
                "SELECT 1 FROM experiment_retrieval_snapshots WHERE experiment_id=?",
                (experiment_id,),
            ).fetchone()
        ):
            raise ValueError("Retrieval definition changed or requires reconciliation")
        if authorize:
            authorize()
        for query_id, retrieval in payloads:
            conn.execute(
                "INSERT INTO experiment_retrieval_snapshots (id,experiment_id,battery_id,query_id,snapshot_version,retrieval_json) VALUES (?,?,?,?,?,json(?))",
                (
                    str(uuid.uuid4()),
                    experiment_id,
                    battery_id,
                    query_id,
                    snapshot_version,
                    to_json(retrieval),
                ),
            )
        policy = from_json(experiment["competitor_policy_json"], default={})
        policy["protocol"] = {"frozen": True, "snapshot_version": snapshot_version}
        conn.execute(
            "UPDATE experiments SET competitor_policy_json=json(?),protocol_snapshot_version=?,updated_at=datetime('now') WHERE id=? AND client_id=?",
            (to_json(policy), snapshot_version, experiment_id, client_id),
        )
        transaction.commit()
    except Exception:
        transaction.rollback()
        raise


def create_snapshot(
    *,
    experiment_id: str,
    battery_id: str,
    query_id: str,
    snapshot_version: int,
    retrieval: Dict[str, Any],
) -> Dict[str, Any]:
    snapshot_id = str(uuid.uuid4())
    conn = get_connection()
    conn.execute(
        """
        INSERT INTO experiment_retrieval_snapshots
            (id, experiment_id, battery_id, query_id, snapshot_version, retrieval_json)
        VALUES (?, ?, ?, ?, ?, json(?))
        """,
        (
            snapshot_id,
            experiment_id,
            battery_id,
            query_id,
            snapshot_version,
            to_json(retrieval) or to_json({}),
        ),
    )
    conn.commit()
    return get_snapshot(snapshot_id=snapshot_id) or {}


def get_snapshot(*, snapshot_id: str) -> Dict[str, Any] | None:
    row = (
        get_connection()
        .execute(
            "SELECT * FROM experiment_retrieval_snapshots WHERE id = ?",
            (snapshot_id,),
        )
        .fetchone()
    )
    return _row(row) if row else None


def get_snapshot_for_query(
    *,
    experiment_id: str,
    query_id: str,
    snapshot_version: int,
) -> Dict[str, Any] | None:
    row = (
        get_connection()
        .execute(
            """
            SELECT * FROM experiment_retrieval_snapshots
            WHERE experiment_id = ? AND query_id = ? AND snapshot_version = ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (experiment_id, query_id, snapshot_version),
        )
        .fetchone()
    )
    return _row(row) if row else None


def list_snapshots(
    *,
    experiment_id: str,
    snapshot_version: Optional[int] = None,
    limit: int = 2000,
) -> List[Dict[str, Any]]:
    conn = get_connection()
    if snapshot_version is None:
        rows = conn.execute(
            """
            SELECT * FROM experiment_retrieval_snapshots
            WHERE experiment_id = ?
            ORDER BY snapshot_version DESC, created_at DESC
            LIMIT ?
            """,
            (experiment_id, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT * FROM experiment_retrieval_snapshots
            WHERE experiment_id = ? AND snapshot_version = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (experiment_id, snapshot_version, limit),
        ).fetchall()
    return [_row(row) for row in rows]


def count_snapshots(
    *,
    experiment_id: str,
    snapshot_version: Optional[int] = None,
) -> int:
    conn = get_connection()
    if snapshot_version is None:
        row = conn.execute(
            "SELECT COUNT(*) AS count FROM experiment_retrieval_snapshots WHERE experiment_id = ?",
            (experiment_id,),
        ).fetchone()
    else:
        row = conn.execute(
            """
            SELECT COUNT(*) AS count FROM experiment_retrieval_snapshots
            WHERE experiment_id = ? AND snapshot_version = ?
            """,
            (experiment_id, snapshot_version),
        ).fetchone()
    return int((row or {"count": 0})["count"])


def latest_snapshot_version(*, experiment_id: str) -> int:
    row = (
        get_connection()
        .execute(
            """
            SELECT MAX(snapshot_version) AS version
            FROM experiment_retrieval_snapshots
            WHERE experiment_id = ?
            """,
            (experiment_id,),
        )
        .fetchone()
    )
    return int((row or {"version": 0})["version"] or 0)


def _row(row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "experiment_id": row["experiment_id"],
        "battery_id": row["battery_id"],
        "query_id": row["query_id"],
        "snapshot_version": int(row["snapshot_version"] or 0),
        "retrieval": from_json(row["retrieval_json"], default={}),
        "created_at": row["created_at"],
    }


__all__ = [
    "commit_protocol",
    "create_snapshot",
    "get_snapshot",
    "get_snapshot_for_query",
    "list_snapshots",
    "count_snapshots",
    "latest_snapshot_version",
]

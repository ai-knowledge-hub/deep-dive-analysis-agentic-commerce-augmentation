"""Scoped append-only diagnostic capture using the existing experiment store."""

import json
from datetime import datetime, timezone

from domain.diagnostics.models import (
    DiagnosticConflict,
    ProtocolDefinition,
    canonical,
    digest,
    validate_observation,
)
from infrastructure.db.core.connection import get_connection
from infrastructure.db.core.transactions import JoinedTransaction


def _scope(conn, client_id, experiment_id):
    experiment = conn.execute(
        "SELECT * FROM experiments WHERE id=? AND client_id=?",
        (experiment_id, client_id),
    ).fetchone()
    if not experiment:
        raise LookupError("Experiment not found")
    product = conn.execute(
        """SELECT p.* FROM products p JOIN brands b ON b.id=p.brand_id
        WHERE p.id=? AND b.client_id=? AND (? IS NULL OR b.id=?)""",
        (
            experiment["product_id"],
            client_id,
            experiment["brand_id"],
            experiment["brand_id"],
        ),
    ).fetchone()
    if not product:
        raise ValueError("Product does not belong to diagnostic scope")
    variants = [
        {
            "id": v["id"],
            "label": v["label"],
            "type": v["type"],
            "payload": json.loads(v["payload_json"] or "{}"),
        }
        for v in conn.execute(
            "SELECT * FROM experiment_variants WHERE experiment_id=? ORDER BY rowid",
            (experiment_id,),
        )
    ]
    return {
        "client_id": client_id,
        "experiment_id": experiment_id,
        "product_id": product["id"],
        "product_name": product["name"],
        "product_snapshot": {
            "name": product["name"],
            "description": product["description"],
            "metadata": json.loads(product["metadata_json"] or "{}"),
        },
        "product_sku": json.loads(product["metadata_json"] or "{}").get("sku"),
        "variants": variants,
    }


def freeze_diagnostic_protocol(
    *, client_id, experiment_id, definition, actor_id, authorize
):
    conn = get_connection()
    tx = JoinedTransaction(conn, "diagnostic_freeze")
    try:
        if authorize() != actor_id:
            raise ValueError("Diagnostic actor changed")
        context = _scope(conn, client_id, experiment_id)
        definition = ProtocolDefinition.model_validate(definition).model_dump(
            mode="json"
        )
        if (
            context["product_sku"]
            and context["product_sku"] != definition["product_sku"]
        ):
            raise ValueError("SKU does not match the experiment product")
        selected = {
            v["id"]: v
            for v in context["variants"]
            if v["id"]
            in {definition["control_variant_id"], definition["candidate_variant_id"]}
        }
        if len(selected) != 2:
            raise ValueError("Both variants must belong to this experiment")
        if any(
            v["payload"].get(key) is not None and type(v["payload"][key]) is not str
            for v in selected.values()
            for key in ("name", "description", "copy")
        ):
            raise ValueError("Representation names and copy must be plain text")

        def is_control(variant):
            return (
                variant["type"] == "baseline"
                or variant["payload"].get("role") == "control"
            )

        if not is_control(selected[definition["control_variant_id"]]) or is_control(
            selected[definition["candidate_variant_id"]]
        ):
            raise ValueError("Select the declared control and a non-control candidate")

        if definition["parent_protocol_id"]:
            parent = _get_protocol(
                conn, client_id, experiment_id, definition["parent_protocol_id"]
            )
            if not parent or parent["definition"]["phase"] != "development":
                raise ValueError("Original development protocol not found")
            if (
                parent["product_snapshot"] != context["product_snapshot"]
                or parent["variants"] != selected
                or any(
                    parent["definition"][k] != definition[k]
                    for k in (
                        "product_sku",
                        "market",
                        "control_variant_id",
                        "candidate_variant_id",
                    )
                )
            ):
                raise ValueError(
                    "Confirmation must retain the original product and representations"
                )
            old_tasks = {
                s["buyer_task"].strip().casefold()
                for s in parent["definition"]["scenarios"]
            }
            old_ids = {s["id"] for s in parent["definition"]["scenarios"]}
            if any(
                s["id"] in old_ids or s["buyer_task"].strip().casefold() in old_tasks
                for s in definition["scenarios"]
            ):
                raise ValueError(
                    "Confirmation requires fresh scenarios; independence still requires external review"
                )
        payload = {
            "schema_version": "merchant-diagnostic.v1",
            "definition": definition,
            "variants": selected,
            "product_id": context["product_id"],
            "product_snapshot": context["product_snapshot"],
            "sku_authority": "catalog metadata"
            if context["product_sku"]
            else "operator supplied",
        }
        request_hash = digest(payload)
        existing = conn.execute(
            "SELECT * FROM diagnostic_protocols WHERE client_id=? AND experiment_id=? AND request_hash=?",
            (client_id, experiment_id, request_hash),
        ).fetchone()
        if existing:
            result = _protocol(existing)
        else:
            count = conn.execute(
                "SELECT count(*) FROM diagnostic_protocols WHERE client_id=? AND experiment_id=?",
                (client_id, experiment_id),
            ).fetchone()[0]
            if count >= 20:
                raise ValueError("Diagnostic protocol version limit reached")
            identity = digest([client_id, experiment_id, request_hash])
            conn.execute(
                "INSERT INTO diagnostic_protocols(id,client_id,experiment_id,version,request_hash,payload_json,actor_id) VALUES (?,?,?,?,?,?,?)",
                (
                    identity,
                    client_id,
                    experiment_id,
                    count + 1,
                    request_hash,
                    canonical(payload),
                    actor_id,
                ),
            )
            result = _get_protocol(conn, client_id, experiment_id, identity)
        tx.commit()
        return result
    except Exception:
        tx.rollback()
        raise


def record_diagnostic_observation(
    *, client_id, experiment_id, protocol_id, observation, actor_id, authorize
):
    conn = get_connection()
    tx = JoinedTransaction(conn, "diagnostic_observe")
    try:
        if authorize() != actor_id:
            raise ValueError("Diagnostic actor changed")
        context = _scope(conn, client_id, experiment_id)
        protocol = _get_protocol(conn, client_id, experiment_id, protocol_id)
        if not protocol:
            raise LookupError("Diagnostic protocol not found")
        payload = validate_observation(
            protocol["definition"], observation, protocol_id=protocol["id"]
        )
        identity = digest(
            [
                client_id,
                experiment_id,
                protocol_id,
                payload["scenario_id"],
                payload["variant_id"],
                payload["pair_id"],
            ]
        )
        request_hash = digest(payload)
        existing = conn.execute(
            "SELECT * FROM diagnostic_observations WHERE id=? AND client_id=? AND experiment_id=? AND protocol_id=?",
            (identity, client_id, experiment_id, protocol_id),
        ).fetchone()
        if existing:
            if existing["request_hash"] != request_hash:
                raise DiagnosticConflict(
                    "This trial already has different evidence; use a new trial ID"
                )
            result = _observation(existing)
        else:
            if _drift(protocol, context):
                raise DiagnosticConflict(
                    "Representations changed; freeze a new protocol before recording"
                )
            if payload["source_metric_id"]:
                metric = conn.execute(
                    "SELECT 1 FROM experiment_metrics WHERE id=? AND experiment_id=? AND variant_id=?",
                    (payload["source_metric_id"], experiment_id, payload["variant_id"]),
                ).fetchone()
                if not metric:
                    raise ValueError(
                        "Metric does not belong to this experiment and variant"
                    )
            if (
                conn.execute(
                    "SELECT count(*) FROM diagnostic_observations WHERE protocol_id=?",
                    (protocol_id,),
                ).fetchone()[0]
                >= 120
            ):
                raise ValueError("Diagnostic observation limit reached")
            conn.execute(
                "INSERT INTO diagnostic_observations(id,client_id,experiment_id,protocol_id,request_hash,payload_json,actor_id) VALUES (?,?,?,?,?,?,?)",
                (
                    identity,
                    client_id,
                    experiment_id,
                    protocol_id,
                    request_hash,
                    canonical(payload),
                    actor_id,
                ),
            )
            result = _observation(
                conn.execute(
                    "SELECT * FROM diagnostic_observations WHERE id=?", (identity,)
                ).fetchone()
            )
        tx.commit()
        return result
    except Exception:
        tx.rollback()
        raise


def load_diagnostic_state(*, client_id, experiment_id, protocol_id=None, authorize):
    conn = get_connection()
    tx = JoinedTransaction(conn, "diagnostic_read")
    try:
        authorize()
        setup = _scope(conn, client_id, experiment_id)
        protocol = _get_protocol(conn, client_id, experiment_id, protocol_id)
        if protocol_id and not protocol:
            raise LookupError("Diagnostic protocol not found")
        rows = (
            conn.execute(
                "SELECT * FROM diagnostic_observations WHERE client_id=? AND experiment_id=? AND protocol_id=? ORDER BY rowid",
                (client_id, experiment_id, protocol["id"]),
            ).fetchall()
            if protocol
            else []
        )
        versions = [
            _protocol(row)
            for row in conn.execute(
                "SELECT * FROM diagnostic_protocols WHERE client_id=? AND experiment_id=? ORDER BY version DESC",
                (client_id, experiment_id),
            )
        ]
        result = {
            "versions": [
                {k: p[k] for k in ("id", "version", "created_at")}
                | {"phase": p["definition"]["phase"]}
                for p in versions
            ],
            "as_of": datetime.now(timezone.utc).isoformat(),
            "setup": setup,
            "protocol": protocol,
            "observations": [_observation(row) for row in rows],
            "representation_changed": _drift(protocol, setup) if protocol else False,
        }
        tx.commit()
        return result
    except Exception:
        tx.rollback()
        raise


def _get_protocol(conn, client_id, experiment_id, protocol_id=None):
    row = conn.execute(
        "SELECT * FROM diagnostic_protocols WHERE client_id=? AND experiment_id=?"
        + (" AND id=?" if protocol_id else "")
        + " ORDER BY version DESC LIMIT 1",
        (client_id, experiment_id, protocol_id)
        if protocol_id
        else (client_id, experiment_id),
    ).fetchone()
    return _protocol(row) if row else None


def _protocol(row):
    payload = json.loads(row["payload_json"])
    if (
        digest(payload) != row["request_hash"]
        or digest([row["client_id"], row["experiment_id"], row["request_hash"]])
        != row["id"]
    ):
        raise ValueError("Diagnostic protocol integrity check failed")
    return {
        **payload,
        "id": row["id"],
        "client_id": row["client_id"],
        "experiment_id": row["experiment_id"],
        "version": row["version"],
        "actor_id": row["actor_id"],
        "created_at": row["created_at"],
    }


def _observation(row):
    payload = json.loads(row["payload_json"])
    expected = digest(
        [
            row["client_id"],
            row["experiment_id"],
            row["protocol_id"],
            payload["scenario_id"],
            payload["variant_id"],
            payload["pair_id"],
        ]
    )
    if digest(payload) != row["request_hash"] or expected != row["id"]:
        raise ValueError("Diagnostic observation integrity check failed")
    return {
        "id": row["id"],
        "actor_id": row["actor_id"],
        "created_at": row["created_at"],
        "observation": payload,
    }


def _drift(protocol, context):
    current = {v["id"]: v for v in context["variants"]}
    return protocol.get("product_snapshot") != context["product_snapshot"] or any(
        current.get(identity) != frozen
        for identity, frozen in protocol["variants"].items()
    )

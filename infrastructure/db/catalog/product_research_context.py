"""Verify the catalog context used by research under its commit lock."""

import hashlib
import json

from domain.commerce.research_context import product_research_context


def context_hash(conn, *, experiment_id, client_id):
    row = conn.execute(
        "SELECT p.* FROM products p JOIN brands b ON b.id=p.brand_id JOIN experiments e ON e.product_id=p.id WHERE e.id=? AND e.client_id=? AND b.client_id=?",
        (experiment_id, client_id, client_id),
    ).fetchone()
    if row is None:
        raise ValueError("Research product is unavailable in this tenant")
    product = dict(row)
    product["metadata"] = json.loads(product.pop("metadata_json") or "{}")
    return hashlib.sha256(product_research_context(product).encode()).hexdigest()

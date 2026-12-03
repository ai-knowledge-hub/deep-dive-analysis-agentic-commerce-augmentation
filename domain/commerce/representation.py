"""Effective product fields used by experiment execution and frozen diagnostics."""


def effective_product_representation(*, product, variant):
    metadata = dict(product.get("metadata") or {})
    payload = variant.get("payload") or {}
    if isinstance(payload.get("metadata"), dict):
        metadata.update(payload["metadata"])
    return {
        "name": payload.get("name") or product.get("name") or "Product",
        "description": payload.get("description") or product.get("description") or "",
        "source": str(metadata.get("source") or "product"),
        "url": metadata.get("offer_url") or metadata.get("url"),
        "price": metadata.get("price"),
        "metadata": metadata,
    }

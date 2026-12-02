"""Source requirements for new and historical frozen retrieval evidence."""

import hashlib
from typing import Any, Dict, List
from urllib.parse import urlsplit


def valid_retrieval_candidate(candidate: Any) -> bool:
    if not isinstance(candidate, dict):
        return False
    name = str(candidate.get("name") or candidate.get("title") or "").strip()
    description = str(candidate.get("description") or candidate.get("summary") or "")
    metadata = candidate.get("metadata") or {}
    if not isinstance(metadata, dict):
        return False
    sources = (candidate.get("source"), metadata.get("retrieval_source"))
    if any(str(source or "").strip().lower() == "fallback" for source in sources):
        return False
    if not name or "research summary unavailable" in name.lower():
        return False
    if description.lower().startswith("research unavailable"):
        return False
    url = candidate.get("url") or candidate.get("source_url")
    if not isinstance(url, str) or any(char.isspace() for char in url):
        return False
    try:
        parsed = urlsplit(url)
        return bool(
            parsed.scheme in {"http", "https"}
            and parsed.hostname
            and not parsed.username
            and not parsed.password
        )
    except ValueError:
        return False


def require_retrieval_evidence(payload: Any) -> list[dict]:
    candidates = payload.get("candidates") if isinstance(payload, dict) else None
    if (
        not isinstance(candidates, list)
        or not candidates
        or type(payload.get("candidate_count")) is not int
        or payload["candidate_count"] != len(candidates)
        or not all(valid_retrieval_candidate(item) for item in candidates)
    ):
        raise ValueError(
            "Retrieval evidence unavailable or invalid; source-backed candidates "
            "are required for every query. Preserve existing snapshots and "
            "prepare a separately approved recovery experiment."
        )
    return candidates


def _optional_price(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _extract_retrieval_candidates(
    *, research: Dict[str, Any] | None, limit: int
) -> List[Dict[str, Any]]:
    candidates: List[Dict[str, Any]] = []
    seen: set[str] = set()

    insights = []
    tool_outputs = []
    if isinstance(research, dict):
        response = research.get("model_response")
        model_failed = isinstance(response, dict) and bool(response.get("error"))
        raw_insights = None if model_failed else research.get("insights")
        if isinstance(raw_insights, list):
            insights = [item for item in raw_insights if isinstance(item, dict)]
        raw_tool_outputs = research.get("tool_outputs")
        if isinstance(raw_tool_outputs, list):
            tool_outputs = [item for item in raw_tool_outputs if isinstance(item, dict)]

    def _append_candidate(
        *,
        name: Any,
        description: Any,
        url: Any,
        source: Any,
        price: Any = None,
    ) -> None:
        name_val = str(name or "").strip()
        if not name_val:
            return
        desc_val = str(description or name_val).strip()
        url_val = str(url or "").strip() or None
        source_val = str(source or "retrieval").strip() or "retrieval"
        if not valid_retrieval_candidate(
            {
                "name": name_val,
                "description": desc_val,
                "url": url_val,
                "source": source_val,
            }
        ):
            return
        key = (url_val or f"{name_val}:{desc_val}")[:256]
        candidate_id = f"retrieval-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:12]}"
        if candidate_id in seen:
            return
        seen.add(candidate_id)
        candidates.append(
            {
                "id": candidate_id,
                "brand_id": None,
                "name": name_val,
                "description": desc_val,
                "source": "retrieval",
                "url": url_val,
                "price": _optional_price(price),
                "confidence": 0.55,
                "metadata": {
                    "retrieval_source": source_val,
                    "source_url": url_val,
                },
            }
        )

    for insight in insights:
        _append_candidate(
            name=insight.get("title") or insight.get("name"),
            description=insight.get("summary"),
            url=insight.get("url") or insight.get("source_url"),
            source=insight.get("source"),
            price=insight.get("price"),
        )
        if len(candidates) >= limit:
            return candidates[:limit]

    for output in tool_outputs:
        source_name = output.get("name") or "retrieval_tool"
        payload = output.get("output")
        if not isinstance(payload, dict) or payload.get("error"):
            continue
        results = payload.get("results")
        if not isinstance(results, list):
            continue
        for item in results:
            if not isinstance(item, dict):
                continue
            _append_candidate(
                name=item.get("name") or item.get("title"),
                description=item.get("snippet") or item.get("summary"),
                url=item.get("url"),
                source=source_name,
                price=item.get("price"),
            )
            if len(candidates) >= limit:
                return candidates[:limit]

    return candidates[:limit]


def _build_retrieval_payload(
    *,
    query_text: str,
    research: Dict[str, Any] | None,
    retrieval_max_results: int,
) -> Dict[str, Any]:
    candidates = _extract_retrieval_candidates(
        research=research or {},
        limit=retrieval_max_results,
    )
    return {
        "query_text": query_text,
        "candidate_count": len(candidates),
        "candidates": candidates,
        "insight_count": len(research.get("insights") or [])
        if isinstance(research, dict)
        else 0,
    }

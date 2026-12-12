"""Read-only result handoff; recorded work never becomes commercial evidence."""

from urllib.parse import urlencode

from application.services.conversation.operator_snapshot import build_operator_snapshot
from application.services.conversation.run_results import measurement_text


def read_workspace_outcome(*, deps, completion_reader, tenant_id, principal_id, run):
    """Reuse scoped receipts and measurements; a second read fences the summary."""
    actions = deps.agent_actions.list_agent_actions(agent_run_id=run["id"], limit=501)
    ended = run.get("status") in {"completed", "failed", "canceled", "cancelled"}
    if not ended and not (
        actions
        and len(actions) <= 500
        and all(a["status"] == "executed" for a in actions)
    ):
        return None
    scope = {"tenant_id": tenant_id, "workflow_id": run["id"]}
    unavailable = {
        "contract": "workspace-outcome.v1",
        "scope": scope,
        "state": "unavailable",
    }
    try:
        kwargs = dict(
            deps=deps,
            completion_reader=completion_reader,
            tenant_id=tenant_id,
            principal_id=principal_id,
            run_id=run["id"],
        )
        snapshot = build_operator_snapshot(**kwargs)
        fresh = build_operator_snapshot(**kwargs)
        if any(
            s["scope"] != {"tenant_id": tenant_id, "principal_id": principal_id}
            or s["run"]["id"] != run["id"]
            for s in (snapshot, fresh)
        ):
            return unavailable
        if snapshot["authority_fence"] != fresh["authority_fence"]:
            return {**unavailable, "state": "stale"}
        return _outcome(snapshot, scope=scope)
    except Exception:
        # Read/integrity failures cannot create a successful result or zero cost.
        return unavailable


def _outcome(snapshot, *, scope):
    completion = snapshot["completion"]
    decision = completion.get("authoritative_decision") or {}
    current = (completion.get("projection") or {}).get("state") == "current"
    verified = bool(
        current
        and completion.get("state") == "current"
        and decision.get("status") == "complete"
        and snapshot["run"]["status"] == "completed"
    )
    results = snapshot["run_results"]
    measurements = (
        [
            {
                "action_id": m["action_id"],
                "metric_id": m["metric"]["id"],
                "role": "control"
                if m["capability"] == "run_control_baseline"
                else "candidate",
                "text": measurement_text(m),
            }
            for m in results["measurements"]
        ]
        if current
        else []
    )
    usage = snapshot["provider_usage"]
    charges = {
        key: usage.get(key)
        for key in (
            "state",
            "coverage",
            "unit",
            "observed_charge",
            "total_request_count",
            "included_request_count",
            "included_reported_request_count",
            "included_unreported_request_count",
            "has_more",
        )
    }
    actions = snapshot["actions"]
    experiment_id = snapshot["run"].get("experiment_id")
    experiment_href = (
        "/experiments?" + urlencode({"experiment_id": experiment_id})
        if experiment_id
        else None
    )
    complete_pair = {m["role"] for m in measurements} == {"control", "candidate"}
    if not verified:
        next_decision = "Review missing or unverified completion evidence before relying on a final result."
    elif not complete_pair:
        next_decision = "Collect the missing comparison evidence before deciding whether to change the product information."
    else:
        next_decision = "Review the comparison, then test the candidate on fresh buyer scenarios before recommending a change."
    return {
        "contract": "workspace-outcome.v1",
        "scope": scope,
        "state": "current",
        "as_of": snapshot["fetched_at"],
        "snapshot_digest": snapshot["snapshot_digest"],
        "completion": {
            "verified": verified,
            "status": decision.get("status"),
            "decision_id": decision.get("decision_id"),
            "evaluated_at": decision.get("evaluated_at"),
        },
        "work": {
            "executed": sum(a["status"] == "executed" for a in actions),
            "included": len(actions),
            "has_more": not snapshot["completeness"]["actions_complete"],
        },
        "measurements": measurements,
        "validation_jobs": [
            {"id": j["id"], "status": j["status"]} for j in results["validation_jobs"]
        ]
        if current
        else [],
        "charges": charges,
        "next_decision": next_decision,
        "limitations": [
            "These are internal screening results, not observed shopping-assistant behaviour or merchant outcomes.",
            "Current seller, stock, delivery and return conditions require separate evidence.",
            "Independent confirmation and a calibrated estimate of improvement are not established by these scores.",
        ],
        "warnings": [w["message"] for w in snapshot["warnings"]],
        "links": {
            "run": "/runs?" + urlencode({"run_id": scope["workflow_id"]}),
            "experiment": experiment_href,
            "diagnostic": experiment_href + "#product-diagnostic"
            if experiment_href
            else None,
        },
    }

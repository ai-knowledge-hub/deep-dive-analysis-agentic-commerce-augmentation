"""Readable measurements with explicit workflow provenance, separate from history."""

import hashlib
import json
import math


def build_run_results(*, tenant_id, workflow_id, actions, effects, completion, experiment, validation_jobs):
    current = (completion.get("projection") or {}).get("state") == "current"
    accepted = {r["task_id"] for r in completion.get("accepted_results", [])
                if r.get("validation_status") == "accepted"} if current else set()
    measurements = []
    accepted_actions = set()
    for action in actions:
        outputs = action.get("outputs") or {}
        if type(outputs) is not dict:
            continue
        effect = effects.get(action["id"]) or {}
        digest = hashlib.sha256(json.dumps(outputs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        if not (action["id"] in accepted and action["status"] == "executed"
                and effect.get("tenant_id") == tenant_id
                and effect.get("workflow_id") == workflow_id
                and effect.get("action_id") == action["id"]
                and effect.get("status") == "succeeded"
                and effect.get("receipt_id") == action.get("receipt_id")
                and effect.get("outputs_hash") == action.get("outputs_hash") == digest):
            continue
        accepted_actions.add(action["id"])
        if action["capability_name"] not in {"run_control_baseline", "run_variant"}:
            continue
        metric = next((m for m in (experiment or {}).get("metrics", [])
                       if m["id"] == outputs.get("metric_id")
                       and m.get("variant_id") == outputs.get("variant_id")), None)
        if metric:
            measurements.append({"action_id": action["id"], "capability": action["capability_name"], "metric": metric})
    return {"state": "current" if current else "unverified", "measurements": measurements,
            "validation_jobs": [j for j in validation_jobs if j.get("agent_action_id") in accepted_actions]}


def result_facts(results, *, experiment_source):
    return [{"id": f"run.metric.{m['metric']['id']}", "category": "metric",
             "text": measurement_text(m), "source": experiment_source,
             "trust": "recorded_untrusted_content",
             "provenance": {"record_type": "experiment_metric", "record_id": m["metric"]["id"]}}
            for m in results.get("measurements", [])]


def measurement_text(measurement):
    label = "Control baseline" if measurement["capability"] == "run_control_baseline" else "Candidate result"
    m = measurement["metric"].get("metrics") or {}
    parts = [f"{label}: {_number(m.get('wins'))} wins across {_number(m.get('total_runs'))} queries",
             f"win rate {_number(m.get('win_rate'), percent=True)}",
             f"average score {_number(m.get('avg_score'), decimals=4)}",
             f"frozen snapshot version {_number(m.get('snapshot_version'))}",
             f"retrieval fallbacks {_number(m.get('retrieval_fallback_runs'))}"]
    return "; ".join(parts) + "."


def render_run_results(snapshot):
    results = snapshot.get("run_results") or {}
    if not results.get("measurements"):
        return None
    paragraphs = [measurement_text(m) for m in results["measurements"]]
    paragraphs.append("These are exploratory screening scores. Customer performance and independent judge agreement are not established by this measurement.")
    jobs = results.get("validation_jobs") or []
    paragraphs.append("Validation for this run: " + (", ".join(str(j.get("status") or "unknown") for j in jobs) + ". Review the linked evidence before relying on it." if jobs else "pending; no accepted synthetic-validation result is linked."))
    paragraphs.append("Earlier experiment validation records do not verify this run. Objective completion: " + str((snapshot["completion"].get("authoritative_decision") or {}).get("status") or "unavailable") + ".")
    return "\n\n".join(paragraphs)


def _number(value, *, decimals=0, percent=False):
    if type(value) not in {int, float} or not math.isfinite(value):
        return "unavailable"
    return f"{value * 100:.0f}%" if percent else f"{value:.{decimals}f}"

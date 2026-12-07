"""Compare recorded assessments without inventing rank, conversion or causal lift."""

from collections import defaultdict
from datetime import datetime, timezone
import json

from domain.diagnostics.models import STAGES, digest
from domain.commerce.representation import effective_product_representation

MODE_LABELS = {
    "manual_inspection": "Operator-reported manual inspection",
    "internal_simulation": "Operator-reported internal simulation",
    "assistant_observation": "Operator-reported assistant observation",
    "merchant_outcome": "Operator-reported merchant outcome",
}


def build_report(protocol, observations, *, as_of=None, representation_changed=False):
    now = as_of or datetime.now(timezone.utc)
    definition = protocol["definition"]
    sources = {s["id"]: s for s in definition["sources"]}
    partitions = defaultdict(list)
    for row in observations:
        c = row["observation"]["conditions"]
        key = tuple(
            c.get(k) for k in ("mode", "capture", "surface", "provider", "model")
        )
        partitions[key].append(row)
    groups = []
    for key, rows in sorted(partitions.items(), key=lambda item: str(item[0])):
        pairs = defaultdict(dict)
        for row in rows:
            o = row["observation"]
            pairs[(o["scenario_id"], o["pair_id"])][o["variant_id"]] = row
        comparisons = []
        for (scenario_id, pair_id), sides in sorted(pairs.items()):
            control = sides.get(definition["control_variant_id"])
            candidate = sides.get(definition["candidate_variant_id"])
            issues = []
            if not control or not candidate:
                issues.append("missing_paired_observation")
            else:
                conditions = []
                for row in (control, candidate):
                    c = dict(row["observation"]["conditions"])
                    c["tools"] = sorted(c["tools"])
                    conditions.append(digest(c))
                if conditions[0] != conditions[1]:
                    issues.append("different_test_conditions")
            for row in sides.values():
                o = row["observation"]
                if o["attempt_status"] != "completed":
                    issues.append("incomplete_attempt")
                observed = _time(o["occurred_at"])
                if o["conditions"]["capture"] != "authored_example":
                    if observed < _time(protocol["created_at"]):
                        issues.append("capture_predates_frozen_protocol")
                    if observed > now:
                        issues.append("observation_after_report_time")
                for finding in o["findings"].values():
                    for ref in finding["source_ids"]:
                        source = sources[ref]
                        if (
                            not _time(source["captured_at"])
                            <= observed
                            <= _time(source["valid_until"])
                        ):
                            issues.append("reference_not_valid_at_observation")
                        if now > _time(source["valid_until"]):
                            issues.append("reference_needs_refresh")
            changes, regressions = [], []
            if control and candidate and not issues:
                for stage in STAGES:
                    before = control["observation"]["findings"][stage]["status"]
                    after = candidate["observation"]["findings"][stage]["status"]
                    if "unknown" in (before, after) or "unobserved" in (before, after):
                        issues.append("incomplete_stage_evidence")
                    if before == "contradicted" and after == "supported":
                        changes.append(stage)
                    if before == "supported" and after == "contradicted":
                        regressions.append(stage)
            comparisons.append(
                {
                    "scenario_id": scenario_id,
                    "pair_id": pair_id,
                    "control": control,
                    "candidate": candidate,
                    "issues": sorted(set(issues)),
                    "reported_improvements": changes,
                    "reported_regressions": regressions,
                }
            )
        complete, improved, regressed = set(), set(), set()
        for scenario in definition["scenarios"]:
            trials = [p for p in comparisons if p["scenario_id"] == scenario["id"]]
            if trials and all(not p["issues"] for p in trials):
                complete.add(scenario["id"])
                if all(
                    p["reported_improvements"] and not p["reported_regressions"]
                    for p in trials
                ):
                    improved.add(scenario["id"])
            if any(p["reported_regressions"] for p in trials):
                regressed.add(scenario["id"])
        flagged = any(
            r["observation"]["material_unsupported_claims"]
            for r in rows
            if r["observation"]["variant_id"] == definition["candidate_variant_id"]
        )
        if key[1] == "authored_example":
            decision = "example_only_collect_real_captures"
        elif flagged or regressed:
            decision = "revise_candidate"
        elif representation_changed or len(complete) != len(definition["scenarios"]):
            decision = "collect_evidence"
        elif improved:
            decision = "ready_for_fresh_scenario_review"
        else:
            decision = "no_supported_change"
        groups.append(
            {
                "mode": key[0],
                "capture": key[1],
                "surface": key[2],
                "provider": key[3],
                "model": key[4],
                "label": "Authored example — no assistant run"
                if key[1] == "authored_example"
                else MODE_LABELS[key[0]],
                "attempt_count": len(rows),
                "paired_trial_count": sum(
                    bool(p["control"] and p["candidate"]) for p in comparisons
                ),
                "expected_scenarios": len(definition["scenarios"]),
                "complete_scenarios": len(complete),
                "reported_improved_scenarios": len(improved),
                "reported_regressed_scenarios": len(regressed),
                "candidate_flagged": flagged,
                "decision": decision,
                "comparisons": comparisons,
            }
        )
    return {
        "schema_version": "merchant-diagnostic.v1",
        "protocol": protocol,
        "representations": {
            role: effective_product_representation(
                product=protocol["product_snapshot"],
                variant=protocol["variants"][definition[f"{role}_variant_id"]],
            )
            for role in ("control", "candidate")
        },
        "as_of": now.isoformat(),
        "representation_changed": representation_changed,
        "groups": groups,
        "independent_confirmation": "unverified",
        "assessment_authority": "Recorded operator assessments; references and captures are not independently attested.",
        "limitation": "Scenario diagnostics do not establish platform rank, calibrated improvement probability or conversion lift. Repeated trials are not independent buyers. This report grants no approval, publication or workflow-completion authority.",
    }


def render_text(report):
    p = report["protocol"]
    d = p["definition"]
    lines = [
        "PRODUCT DIAGNOSTIC",
        f"Product: {d['product_sku']} · Market: {d['market']}",
        f"Protocol: {p['id']} · Version {p['version']} · {d['phase']}",
        f"Report time: {report['as_of']}",
        "",
        "Proposed information repair:",
        _quoted(d["proposed_repair"]),
        "",
        report["assessment_authority"],
        report["limitation"],
        "Independent confirmation: unverified.",
    ]
    lines += ["", "FROZEN REPRESENTATIONS"]
    lines.append(
        "Effective experiment inputs; offer values are not independently verified."
    )
    for role in ("control", "candidate"):
        variant = p["variants"][d[f"{role}_variant_id"]]
        effective = report["representations"][role]
        lines += [
            role.upper() + ": " + _quoted(variant["label"]),
            "Name: " + _quoted(effective["name"]),
            "Description: " + _quoted(effective["description"]),
            "Price: " + _quoted(effective["price"]),
            "Currency: " + _quoted(effective["metadata"].get("currency")),
            "Offer URL: " + _quoted(effective["url"]),
            "Source: " + _quoted(effective["source"]),
            "Effective metadata: " + _quoted(effective["metadata"]),
        ]
        if variant["payload"].get("copy"):
            lines.append(
                "Additional variant copy (not used by experiment runner): "
                + _quoted(variant["payload"]["copy"])
            )
    if report["representation_changed"]:
        lines.append(
            "The current representation differs from the frozen protocol. Freeze a new version before retesting."
        )
    if not report["groups"]:
        lines.append(
            "No observations recorded. All scenario findings remain unobserved."
        )
    scenarios = {s["id"]: s for s in d["scenarios"]}
    for g in report["groups"]:
        lines += [
            "",
            f"EVIDENCE: {g['label']} · {_quoted(g['surface'])}",
            f"Decision: {g['decision'].replace('_', ' ')}",
            f"Complete scenarios: {g['complete_scenarios']}/{g['expected_scenarios']}; attempts: {g['attempt_count']}; paired trials: {g['paired_trial_count']}.",
            f"Reported improved scenarios: {g['reported_improved_scenarios']}; regressions: {g['reported_regressed_scenarios']}.",
        ]
        seen = set()
        for pair in g["comparisons"]:
            seen.add(pair["scenario_id"])
            lines += [
                "",
                f"Buyer task: {_quoted(scenarios[pair['scenario_id']]['buyer_task'])}",
                f"Trial: {_quoted(pair['pair_id'])}; issues: {', '.join(pair['issues']) or 'none recorded'}",
            ]
            for side in ("control", "candidate"):
                row = pair[side]
                lines.append(side.upper())
                if not row:
                    lines.append("Unobserved — no recorded attempt.")
                    continue
                o = row["observation"]
                lines.append(
                    f"Capture: {row['id']}; actor: {_quoted(row['actor_id'])}; recorded: {row['created_at']}; attempt: {o['attempt_status']}."
                )
                lines.append(
                    f"Cost (operator supplied): {o['cost_amount']} {o['cost_unit']}"
                    if o["cost_amount"] is not None
                    else "Cost: unknown."
                )
                lines += [
                    "Observed at: " + o["occurred_at"],
                    "Conditions (operator supplied): " + _quoted(o["conditions"]),
                    "Captured response or failure note: " + _quoted(o["response"]),
                ]
                provenance = o.get("provenance")
                if provenance:
                    lines += [
                        "Review: operator-recorded confirmation; not independent attestation.",
                        "Actual prompt: " + _quoted(provenance["prompt"])
                        if provenance["prompt"] is not None
                        else "Prompt unavailable: "
                        + _quoted(provenance["prompt_unavailable_reason"]),
                        "Conversation reference: "
                        + _quoted(provenance["conversation_url"]),
                        "Presentation note: "
                        + _quoted(provenance["presentation_note"]),
                    ]
                else:
                    lines.append(
                        "Prompt provenance and review confirmation: not recorded (legacy capture)."
                    )
                for stage in STAGES:
                    f = o["findings"][stage]
                    lines.append(
                        f"  {stage.replace('_', ' ')}: {f['status']} — {_quoted(f['reason'])} [{', '.join(f['source_ids'])}]"
                    )
                if o["material_unsupported_claims"]:
                    lines.append(
                        "Material unsupported claims: "
                        + _quoted(o["material_unsupported_claims"])
                    )
        for sid in scenarios.keys() - seen:
            lines.append(
                f"Unobserved buyer task: {_quoted(scenarios[sid]['buyer_task'])}"
            )
    lines += ["", "FROZEN REFERENCES (operator supplied)"]
    for source in d["sources"]:
        lines += [
            f"{source['id']}: {source['url']} · {source['source_class']}",
            f"Captured: {source['captured_at']}; recheck by: {source['valid_until']}; excerpt SHA-256: {digest(source['excerpt'])}",
            _quoted(source["excerpt"]),
        ]
    return "\n".join(lines) + "\n"


def _time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _quoted(value):
    return json.dumps(value, ensure_ascii=False)

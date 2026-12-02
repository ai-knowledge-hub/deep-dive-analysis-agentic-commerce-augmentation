"""Preserve historical plan bytes across ledger-backed input normalization.

This changes only the compiler's view. Execution and approvals still use the
exact normalized payload; immutable task rows and their hashes stay untouched.
"""

import hashlib
import json

from domain.workflow.approval_serialization import approval_envelope_from_payload
from domain.workflow.capability_inputs import canonicalize_inputs
from infrastructure.db.workflow.semantic_validation import validate_approval_bundles_locked


def historical_plan_inputs(conn, *, run, actions):
    planned = {row["source_action_id"]: row for row in conn.execute(
        "SELECT * FROM workflow_compatibility_tasks WHERE tenant_id=? AND workflow_id=?",
        (run["client_id"], run["id"]),
    )}
    changed = [a for a in actions if a["id"] in planned
               and a["inputs_hash"] != planned[a["id"]]["input_hash"]]
    if not changed:
        return actions
    validate_approval_bundles_locked(conn, tenant_id=run["client_id"], workflow_id=run["id"])
    release = conn.execute(
        "SELECT * FROM agent_registry_versions WHERE registry_fingerprint=?",
        (run["registry_fingerprint"],),
    ).fetchone()
    if release is None:
        return actions
    payload = json.loads(release["payload_json"])
    if (_digest(payload) != run["registry_fingerprint"]
            or payload.get("registry_version") != run["registry_version"]):
        raise ValueError("normalization registry is not the pinned release")
    contracts = {c["name"]: c for c in payload["capabilities"]}
    replacements = {}
    for action in changed:
        contract = contracts.get(action["capability_name"])
        approval = conn.execute(
            "SELECT p.* FROM approval_records p JOIN agent_actions a ON a.approval_id=p.approval_id "
            "WHERE a.id=? AND p.action_id=a.id AND p.tenant_id=? AND p.workflow_id=?",
            (action["id"], run["client_id"], run["id"]),
        ).fetchone()
        if contract is None or approval is None:
            continue
        binding = approval_envelope_from_payload(json.loads(approval["envelope_json"])).binding
        original = json.loads(planned[action["id"]]["input_json"])
        normalized = canonicalize_inputs(defaults=contract.get("default_inputs", {}),
                                         canonicalizers=contract.get("input_canonicalizers", {}),
                                         inputs=original)
        if not (
            _digest(action["inputs"]) == action["inputs_hash"] == binding.input_hash
            and _text(normalized) == _text(action["inputs"])
            and binding.tenant_id == run["client_id"]
            and binding.workflow_id == run["id"]
            and binding.action_id == action["id"]
            and binding.registry_fingerprint == run["registry_fingerprint"]
            and binding.registry_version == run["registry_version"]
            and binding.capability_id == action["capability_name"]
            and binding.tool_id == contract["tool_id"] == action["tool_id"]
            and contract["default_version"] == action["capability_version"]
            and binding.effect_class.value == contract["effect_class"] == action["effect_class"]
        ):
            continue
        replacements[action["id"]] = {**action, "inputs": original,
                                      "inputs_hash": planned[action["id"]]["input_hash"]}
    return [replacements.get(a["id"], a) for a in actions]


def _text(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _digest(value):
    return hashlib.sha256(_text(value).encode()).hexdigest()

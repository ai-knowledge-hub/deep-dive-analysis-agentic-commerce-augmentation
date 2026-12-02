"""Reconstruct bounded host receipt provenance independently of the writer."""

import hashlib
import json

from domain.workflow.approval_serialization import approval_envelope_from_payload
from domain.workflow.host_receipts import HOST_RECEIPT_CAPABILITIES


def validate_host_receipt(conn, *, effect, snapshot):
    binding = approval_envelope_from_payload(snapshot["approval_envelope"]).binding
    contract = snapshot["capability_contract"]
    action = conn.execute(
        "SELECT * FROM agent_actions WHERE id = ? AND agent_run_id = ?",
        (effect["action_id"], effect["workflow_id"]),
    ).fetchone()
    if action is None:
        raise ValueError("host receipt action is unavailable")
    approval = conn.execute(
        "SELECT * FROM approval_records WHERE tenant_id=? AND workflow_id=? AND approval_id=?",
        (effect["tenant_id"], effect["workflow_id"], effect["approval_id"]),
    ).fetchone()
    if approval is None:
        raise ValueError("host receipt approval is unavailable")
    fulfilled = approval_envelope_from_payload(json.loads(approval["envelope_json"]))
    outputs = json.loads(action["outputs_json"])
    digest = hashlib.sha256(
        json.dumps(
            outputs,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode()
    ).hexdigest()
    if not (
        contract.get("name") in HOST_RECEIPT_CAPABILITIES
        and contract.get("name") == binding.capability_id == action["capability_name"]
        and contract.get("tool_id") == binding.tool_id == action["tool_id"]
        and contract.get("effect_class") == binding.effect_class.value
        and contract.get("effect_class") == action["effect_class"]
        and contract.get("effect_class") in {"read", "recommend", "write_low_risk"}
        and effect["receipt_id"] == f"host-completion:{effect['execution_id']}"
        and action["status"] == "executed"
        and action["approval_id"] == effect["approval_id"]
        and fulfilled.binding == binding
        and fulfilled.fulfillment_receipt_id == effect["receipt_id"]
        and action["approval_envelope_digest"] == approval["envelope_digest"]
        and action["receipt_id"] == effect["receipt_id"]
        and type(outputs) is dict
        and digest == action["outputs_hash"] == effect["outputs_hash"]
    ):
        raise ValueError("host receipt provenance is incomplete")

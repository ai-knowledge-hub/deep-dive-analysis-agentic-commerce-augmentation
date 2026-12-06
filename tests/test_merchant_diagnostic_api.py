"""A browser assertion attests capture identity, never the truth of its findings."""

import base64
import hashlib
import hmac
import json
import time

from fastapi.testclient import TestClient
import pytest

from api.main import app
from application.services.diagnostics.service import DiagnosticService
from shared.config.env import get_settings
from shared.db.connection import get_connection
from tests.modules.test_merchant_diagnostics import (
    diagnostic as diagnostic,
    observation,
)

READ = "diagnostic-read-test-secret-0123456789"
WRITE = "diagnostic-write-test-secret-0123456789"


def signed(payload, *, secret=None, **changes):
    body = json.dumps(payload, separators=(",", ":"))
    claims = {
        "aud": "merchant-diagnostic-api.v1",
        "sub": "reviewer",
        "tenant": payload["client_id"],
        "op": payload["operation"],
        "body_hash": hashlib.sha256(body.encode()).hexdigest(),
        "iat": int(time.time()),
        "exp": int(time.time()) + 60,
        **changes,
    }
    encoded = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    token = (
        encoded
        + "."
        + hmac.new(
            (secret or (READ if payload["operation"] == "read" else WRITE)).encode(),
            encoded.encode(),
            hashlib.sha256,
        ).hexdigest()
    )
    return body, {"Content-Type": "application/json", "X-Diagnostic-Assertion": token}


@pytest.fixture
def api(diagnostic, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "operator_bff_signing_secret", READ)
    monkeypatch.setattr(settings, "operator_command_bff_signing_secret", WRITE)
    deps = diagnostic[1]
    deps.users.ensure_user("reviewer")
    deps.clients.add_client_user(client_id="a", user_id="reviewer", role="operator")
    return TestClient(app), diagnostic


def send(api, operation, **extra):
    client, data = api
    payload = {
        "client_id": "a",
        "experiment_id": data[2]["id"],
        "operation": operation,
        **extra,
    }
    body, headers = signed(payload)
    return client.post("/diagnostics", content=body, headers=headers)


def test_route_freezes_captures_replays_and_renders_without_learning_or_effects(api):
    assert send(api, "read").json()["report"] is None
    frozen = send(api, "freeze", definition=api[1][4])
    assert frozen.status_code == 200, frozen.text
    protocol = frozen.json()["protocol"]
    first = send(
        api, "observe", protocol_id=protocol["id"], observation=observation(api[1])
    )
    assert first.status_code == 200, first.text
    assert (
        send(
            api, "observe", protocol_id=protocol["id"], observation=observation(api[1])
        ).json()
        == first.json()
    )
    assert (
        send(
            api,
            "observe",
            protocol_id=protocol["id"],
            observation=observation(api[1], response="Changed"),
        ).status_code
        == 409
    )
    report = send(api, "read").json()
    assert report["can_record"] is True
    assert report["setup"]["client_id"] == "a"
    assert report["report"]["protocol"]["experiment_id"] == api[1][2]["id"]
    assert "Operator-reported internal simulation" in report["text"]
    for table in (
        "belief_revisions",
        "approval_effect_executions",
        "provider_usage_requests",
    ):
        assert not get_connection().execute(f"SELECT 1 FROM {table}").fetchone()


@pytest.mark.parametrize(
    "change",
    [
        {"aud": "operator-workspace-api"},
        {"op": "read"},
        {"tenant": "b"},
        {"body_hash": "0" * 64},
        {"exp": 1},
        {"sub": "intruder"},
    ],
)
def test_assertion_substitution_never_writes(api, change):
    client, data = api
    payload = {
        "client_id": "a",
        "experiment_id": data[2]["id"],
        "operation": "freeze",
        "definition": data[4],
    }
    body, headers = signed(payload, **change)
    assert client.post("/diagnostics", content=body, headers=headers).status_code == (
        403 if "sub" in change else 401
    )
    assert not get_connection().execute("SELECT 1 FROM diagnostic_protocols").fetchone()


def test_read_key_missing_auth_and_cross_tenant_access_fail_closed(api):
    client, data = api
    payload = {
        "client_id": "a",
        "experiment_id": data[2]["id"],
        "operation": "freeze",
        "definition": data[4],
    }
    assert client.post("/diagnostics", json=payload).status_code == 401
    body, headers = signed(payload, secret=READ)
    assert client.post("/diagnostics", content=body, headers=headers).status_code == 401
    payload = {"client_id": "b", "experiment_id": data[2]["id"], "operation": "read"}
    body, headers = signed(payload)
    assert client.post("/diagnostics", content=body, headers=headers).status_code == 403


def test_live_role_is_rechecked_under_final_lock(api, monkeypatch):
    original = DiagnosticService.freeze

    def revoked(self, **kwargs):
        conn = get_connection()
        conn.execute(
            "UPDATE client_users SET role='analyst' WHERE client_id='a' AND user_id='reviewer'"
        )
        conn.commit()
        return original(self, **kwargs)

    monkeypatch.setattr(DiagnosticService, "freeze", revoked)
    assert send(api, "freeze", definition=api[1][4]).status_code == 403
    assert send(api, "read").json()["can_record"] is False
    assert not get_connection().execute("SELECT 1 FROM diagnostic_protocols").fetchone()


def test_inactive_human_and_oversized_capture_are_rejected(api):
    conn = get_connection()
    conn.execute(
        "INSERT INTO principals(id,principal_type,status) VALUES ('human:reviewer','human','inactive')"
    )
    conn.commit()
    assert send(api, "read").status_code == 401
    assert api[0].post("/diagnostics", content=b"x" * 131073).status_code == 413


def test_structured_payload_cannot_smuggle_effect_or_false_capture_mode(api):
    assert send(api, "freeze", definition=api[1][4], approve=True).status_code == 422
    value = observation(api[1])
    value["conditions"].update(mode="merchant_outcome", capture="authored_example")
    assert (
        send(api, "observe", protocol_id="unknown", observation=value).status_code
        == 422
    )


def test_membership_in_both_tenants_does_not_allow_cross_scope_experiment_reads(api):
    api[1][1].clients.add_client_user(client_id="b", user_id="reviewer", role="owner")
    payload = {"client_id": "b", "experiment_id": api[1][2]["id"], "operation": "read"}
    body, headers = signed(payload)
    assert api[0].post("/diagnostics", content=body, headers=headers).status_code == 404


def test_guided_route_preserves_review_and_provenance_without_exposing_credentials(api):
    from tests.modules.test_guided_diagnostic_capture import guided

    p = send(api, "freeze", definition=api[1][4]).json()["protocol"]
    value = guided(api[1], p)
    value["provenance"]["findings_confirmed"] = False
    assert (
        send(api, "observe", protocol_id=p["id"], observation=value).status_code == 422
    )
    assert (
        not get_connection().execute("SELECT 1 FROM diagnostic_observations").fetchone()
    )
    value["provenance"]["findings_confirmed"] = True
    saved = send(api, "observe", protocol_id=p["id"], observation=value)
    assert saved.status_code == 200, saved.text
    assert (
        saved.json()["observation"]["observation"]["provenance"] == value["provenance"]
    )
    result = send(api, "read").json()
    assert "Actual prompt:" in result["text"]
    assert result["report"]["independent_confirmation"] == "unverified"
    value["provenance"]["conversation_url"] = (
        "https://user:route-test-secret@example.com/chat"
    )
    rejected = send(api, "observe", protocol_id=p["id"], observation=value)
    assert rejected.status_code == 422 and "route-test-secret" not in rejected.text
    assert (
        get_connection()
        .execute("SELECT count(*) FROM diagnostic_observations")
        .fetchone()[0]
        == 1
    )

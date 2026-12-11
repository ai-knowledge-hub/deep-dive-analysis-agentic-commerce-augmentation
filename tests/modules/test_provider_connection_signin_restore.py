"""Fresh verified logins restore access, never approvals, budgets or paid work."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import json
from threading import Event
from urllib.parse import parse_qs, urlparse

import pytest

from infrastructure.db.core.connection import get_connection
from infrastructure.llm import session_connections as memory
from tests.modules.test_operator_workspace import workspace_api as workspace_api
from tests.modules.test_provider_checkpoint_recovery import pending as pending
from tests.modules.test_session_provider_connections import (
    KEY,
    OWNER,
    _new_session_run,
    connect,
    session_api as session_api,
    signed,
    store as store,
)
from tests.modules.test_time_bounded_provider_connections import _execution_evidence

NEW_LOGIN = (*OWNER[:2], "fresh-verified-login")


def request(client, payload, owner=NEW_LOGIN):
    body, headers = signed(payload, owner=owner)
    return client.post("/provider-sessions", content=body, headers=headers)


def begin(manager, owner, retention):
    result = manager.begin(
        owner=owner,
        callback="http://localhost/callback",
        ceiling="5",
        retention=retention,
    )
    return parse_qs(urlparse(result["authorization_url"]).query)["state"][0]


@pytest.mark.parametrize("owner", [None, OWNER[:2], (*OWNER[:2], "")])
def test_restoration_still_requires_a_login_identity(store, owner):
    connect(store, retention="until_expiry")
    assert store[0].state(owner=owner) == {"connected": False}


def test_same_user_login_restores_exact_access_without_network_or_extended_expiry(
    store, monkeypatch
):
    connect(store, retention="until_expiry")
    manager, clock, _ = store
    before = manager.state(owner=OWNER)
    binding = manager.binding(owner=OWNER, identity=before["connection_id"])

    def forbidden(*args):
        pytest.fail("Restoring a live connection must not exchange or inspect a key")

    for name in ("exchange_code", "read_key_budget", "read_models"):
        monkeypatch.setattr(memory, name, forbidden)
    clock[0] += 1800
    for owner in (NEW_LOGIN, OWNER, NEW_LOGIN):
        assert manager.state(owner=owner) == before
        assert manager.heartbeat(owner=owner) == before
        assert (
            manager.binding(owner=owner, identity=binding["connection_id"]) == binding
        )
    assert len(manager._connections) == 1 and not manager._pending
    assert KEY not in json.dumps(before)


@pytest.mark.parametrize("loss", ["disconnect", "expiry", "restart"])
def test_new_login_cannot_restore_forgotten_or_expired_credentials(store, loss):
    connect(store, retention="until_expiry")
    manager, clock, _ = store
    original = manager._connections[manager.state(owner=OWNER)["connection_id"]]
    if loss == "disconnect":
        manager.disconnect(owner=NEW_LOGIN)
    elif loss == "expiry":
        clock[0] = original.expires
    else:
        manager = memory.SessionConnections(schedule=False)
    assert manager.state(owner=NEW_LOGIN) == {"connected": False}
    assert manager.state(owner=OWNER) == {"connected": False}
    if loss != "restart":
        assert original.key == ""


@pytest.mark.parametrize(
    "existing,requested",
    [
        ("until_expiry", "until_expiry"),
        ("until_expiry", "page_session"),
        ("page_session", "until_expiry"),
    ],
)
def test_new_login_cannot_silently_replace_a_live_account_connection(
    store, existing, requested
):
    connect(store, retention=existing)
    before = store[0].state(owner=OWNER)
    with pytest.raises(ValueError, match="explicitly disconnect"):
        begin(store[0], NEW_LOGIN, requested)
    assert store[0].state(owner=OWNER) == before and not store[0]._pending


@pytest.mark.parametrize("next_retention", ["until_expiry", "page_session"])
def test_pending_oauth_stays_login_bound_and_cannot_resurrect_after_replacement(
    store, monkeypatch, next_retention
):
    manager = store[0]
    state = begin(manager, OWNER, "until_expiry")
    with pytest.raises(ValueError, match="sign-in session"):
        manager.complete(owner=NEW_LOGIN, state=state, code="not-yours")
    entered, release = Event(), Event()

    def exchange(*args):
        entered.set()
        assert release.wait(5)
        return KEY

    monkeypatch.setattr(memory, "exchange_code", exchange)
    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(manager.complete, owner=OWNER, state=state, code="original")
        assert entered.wait(5)
        try:
            replacement = begin(manager, NEW_LOGIN, next_retention)
        finally:
            release.set()
        with pytest.raises(ValueError, match="canceled or replaced"):
            task.result(timeout=5)
    assert not manager._connections and state not in manager._pending
    result = manager.complete(owner=NEW_LOGIN, state=replacement, code="replacement")
    assert manager.state(owner=NEW_LOGIN)["connection_id"] == result["connection_id"]
    assert len(manager._connections) == 1


def test_new_login_can_cancel_account_pending_authorization_without_reviving_it(store):
    state = begin(store[0], OWNER, "until_expiry")
    store[0].disconnect(owner=NEW_LOGIN)
    with pytest.raises(ValueError, match="expired"):
        store[0].complete(owner=OWNER, state=state, code="late")
    assert not store[0]._pending and not store[0]._connections


@pytest.mark.parametrize(
    "denial", [None, "membership", "role", "principal", "signature"]
)
def test_signed_restore_checks_current_authority_and_cannot_approve_or_spend(
    session_api, denial
):
    client, deps, connection, run, _ = _new_session_run(
        session_api, retention="until_expiry"
    )
    conn = get_connection()
    if denial == "membership":
        conn.execute("DELETE FROM client_users")
    elif denial == "role":
        conn.execute("UPDATE client_users SET role='viewer'")
    elif denial == "principal":
        conn.execute("UPDATE principals SET status='revoked' WHERE id=?", (OWNER[1],))
    conn.commit()
    before = _execution_evidence()
    payload = {"operation": "state"}
    if denial == "signature":
        response = client.post("/provider-sessions", json=payload)
    else:
        response = request(client, payload)
    assert response.status_code == (
        200 if denial is None else 401 if denial in {"signature", "principal"} else 403
    ), response.text
    assert _execution_evidence() == before and KEY not in response.text
    if denial is None:
        original = connection[0].state(owner=OWNER)
        assert response.json() == original
        action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
        refused = request(
            client,
            {"operation": "step", "run_id": run["id"], "action_id": action["id"]},
        )
        assert refused.status_code == 409, refused.text
        assert (
            deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
            == "proposed"
        )
        assert not conn.execute("SELECT 1 FROM provider_usage_requests").fetchone()


@pytest.mark.parametrize("pending", ["until_expiry"], indirect=True)
@pytest.mark.parametrize("exhausted", [False, True])
def test_new_login_continues_only_missing_paid_work_under_the_original_budget(
    pending, exhausted
):
    client, deps, connection, run, action, calls, state = pending
    conn = get_connection()
    before = _execution_evidence()
    request_before = dict(
        conn.execute("SELECT * FROM provider_usage_requests").fetchone()
    )
    response_before = dict(
        conn.execute("SELECT * FROM provider_response_checkpoints").fetchone()
    )
    assert request(client, {"operation": "state"}).json()["connected"]
    assert _execution_evidence() == before and len(calls) == 1
    connection[2][0] = Decimal("5") if exhausted else Decimal("0.001")
    result = request(
        client,
        {
            "operation": "continue",
            "run_id": run["id"],
            "action_id": action["id"],
            "checkpoint_digest": state["checkpoint_digest"],
        },
    )
    assert result.status_code == (409 if exhausted else 200), result.text
    assert len(calls) == (1 if exhausted else 2)
    assert (
        dict(
            conn.execute(
                "SELECT * FROM provider_usage_requests WHERE call_id=?",
                (request_before["call_id"],),
            ).fetchone()
        )
        == request_before
    )
    assert (
        dict(
            conn.execute(
                "SELECT * FROM provider_response_checkpoints WHERE call_id=?",
                (response_before["call_id"],),
            ).fetchone()
        )
        == response_before
    )
    assert deps.agent_actions.get_agent_action(action_id=action["id"])["status"] == (
        "executing" if exhausted else "executed"
    )
    assert [
        tuple(r) for r in conn.execute("SELECT * FROM provider_budget_declarations")
    ] == before["provider_budget_declarations"]

"""Synthetic providers and real governed routes: retained access grants no effects."""

from datetime import datetime, timezone
from decimal import Decimal
import json
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

from api.main import app
from api.routes import agent_runs_control, agent_runs_commands
from api.runtime_composition import default_runtime, default_worker
from application.services.agent_runtime.runtime import AgentRuntimeError
from application.services.agent_runtime.scheduler import AgentRuntimeSchedulerService
from infrastructure.db.core.connection import get_connection
from infrastructure.llm import session_connections as memory
from tests.modules.test_operator_workspace import (
    workspace_api as workspace_api,
    prepare,
    confirm,
)
from tests.modules.test_provider_checkpoint_recovery import (
    pending as pending,
    operation,
)
from tests.modules.test_session_provider_connections import (
    KEY,
    OWNER,
    _new_session_run,
    connect,
    session_api as session_api,
    signed,
    store as store,
)
from tests.modules.test_phase2_pilot_recovery import approve_first
from tests.modules.test_provider_budget_evidence import paid


def test_retention_is_explicit_signed_and_cannot_be_added_to_other_operations(
    session_api,
):
    client, _, connection = session_api
    payload = {"operation": "begin", "ceiling": "5", "retention": "until_expiry"}
    body, headers = signed(payload)
    response = client.post("/provider-sessions", content=body, headers=headers)
    assert response.status_code == 200, response.text
    state = parse_qs(urlparse(response.json()["authorization_url"]).query)["state"][0]
    body, headers = signed({"operation": "complete", "state": state, "code": "code"})
    response = client.post("/provider-sessions", content=body, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["retention"] == "until_expiry"
    assert "disconnect_token" not in response.json() and KEY not in response.text
    assert response.json()["lease_expires_at"] is None
    # Changing the retention choice invalidates the original body-bound assertion.
    _, headers = signed({"operation": "begin", "ceiling": "5"})
    assert (
        client.post(
            "/provider-sessions", content=json.dumps(payload), headers=headers
        ).status_code
        == 401
    )
    body, headers = signed({"operation": "state", "retention": "until_expiry"})
    assert (
        client.post("/provider-sessions", content=body, headers=headers).status_code
        == 400
    )
    assert connection[0].state(owner=OWNER)["connected"]


def test_review_pauses_do_not_erase_or_extend_a_retained_connection(store):
    result, _ = connect(store, retention="until_expiry")
    manager, clock, _ = store
    expiry = result["expires_at"]
    binding = manager.binding(owner=OWNER, identity=result["connection_id"])
    started = clock[0]
    for elapsed in (121, 1800, 3599):
        clock[0] = started + elapsed
        assert manager.state(owner=OWNER)["connection_id"] == result["connection_id"]
        assert manager.heartbeat(owner=OWNER)["expires_at"] == expiry
        assert (
            manager.credentials(
                tenant_id=OWNER[0], principal_id=OWNER[1], binding=binding
            )["api_key"]
            == KEY
        )
    saved = manager._connections[result["connection_id"]]
    clock[0] = started + 3600
    assert manager.state(owner=OWNER) == {"connected": False}
    assert saved.key == ""
    with pytest.raises(ValueError):
        manager.credentials(tenant_id=OWNER[0], principal_id=OWNER[1], binding=binding)


def test_provider_expiry_is_an_earlier_absolute_limit(store, monkeypatch):
    manager, clock, _ = store
    read = memory.read_key_budget
    expires = datetime.fromtimestamp(clock[0] + 300, timezone.utc).isoformat()
    monkeypatch.setattr(
        memory, "read_key_budget", lambda key: {**read(key), "expires_at": expires}
    )
    result, _ = connect(store, retention="until_expiry")
    assert datetime.fromisoformat(result["expires_at"]) == datetime.fromisoformat(
        expires
    )
    clock[0] += 299
    assert manager.heartbeat(owner=OWNER)["connected"]
    clock[0] = datetime.fromisoformat(expires).timestamp()
    assert manager.state(owner=OWNER) == {"connected": False}


@pytest.mark.parametrize("retention", ["forever", "", None, []])
def test_invalid_retention_never_starts_authorization(store, retention):
    with pytest.raises(ValueError):
        store[0].begin(
            owner=OWNER,
            callback="http://localhost/callback",
            ceiling="5",
            retention=retention,
        )
    assert not store[0]._pending and not store[0]._connections


@pytest.mark.parametrize("field", [0, 1])
def test_retention_does_not_expand_tenant_or_user_ownership(store, field):
    result, _ = connect(store, retention="until_expiry")
    stranger = list(OWNER)
    stranger[field] = "another-scope"
    assert store[0].state(owner=tuple(stranger)) == {"connected": False}
    with pytest.raises(ValueError):
        store[0].binding(owner=tuple(stranger), identity=result["connection_id"])
    store[0].disconnect(owner=tuple(stranger))
    assert store[0].state(owner=OWNER)["connected"]


def test_legacy_unload_cannot_revoke_retained_access_but_explicit_disconnect_can(store):
    result, _ = connect(store, retention="until_expiry")
    manager = store[0]
    saved = manager._connections[result["connection_id"]]
    manager.forget(identity=saved.identity, token=saved.disconnect_token)
    assert manager.state(owner=OWNER)["connected"]
    # A new authorization attempt cannot silently replace a retained key.
    with pytest.raises(ValueError, match="explicitly disconnect"):
        manager.begin(
            owner=OWNER,
            callback="http://localhost/callback",
            ceiling="5",
            retention="until_expiry",
        )
    assert manager.state(owner=OWNER)["connection_id"] == saved.identity
    assert not manager._pending
    manager.disconnect(owner=OWNER)
    assert saved.key == "" and manager.state(owner=OWNER) == {"connected": False}
    assert memory.SessionConnections(schedule=False).state(owner=OWNER) == {
        "connected": False
    }


def test_retained_connection_never_persists_the_key_or_approves_a_run(session_api):
    client, deps, connection, run, _ = _new_session_run(
        session_api, retention="until_expiry"
    )
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    declaration = dict(
        get_connection()
        .execute("SELECT * FROM provider_budget_declarations")
        .fetchone()
    )
    connection[1][0] += 121
    assert operation(client, run, action).status_code == 409
    assert (
        not get_connection().execute("SELECT 1 FROM provider_usage_requests").fetchone()
    )
    assert (
        dict(
            get_connection()
            .execute("SELECT * FROM provider_budget_declarations")
            .fetchone()
        )
        == declaration
    )
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "proposed"
    )
    for table in (
        "agent_runs",
        "provider_budget_declarations",
        "operator_run_creation_proposals",
        "turns",
    ):
        assert KEY not in json.dumps(
            [tuple(r) for r in get_connection().execute(f"SELECT * FROM {table}")],
            default=str,
        )


@pytest.mark.parametrize("pending", ["until_expiry"], indirect=True)
@pytest.mark.parametrize("blocked", [False, True], ids=["resume", "budget-denied"])
def test_paid_checkpoint_after_review_pause_preserves_approval_budget_and_request_identity(
    pending, blocked
):
    client, deps, connection, run, action, calls, state = pending
    conn = get_connection()
    original = dict(conn.execute("SELECT * FROM provider_usage_requests").fetchone())
    response = dict(
        conn.execute("SELECT * FROM provider_response_checkpoints").fetchone()
    )
    approval = deps.agent_actions.get_agent_action(action_id=action["id"])[
        "approval_id"
    ]
    connection[1][0] += 121
    connection[2][0] = Decimal("5") if blocked else Decimal("0.001")
    assert connection[0].state(owner=OWNER)["connected"]
    result = operation(
        client, run, action, "continue", checkpoint_digest=state["checkpoint_digest"]
    )
    assert result.status_code == (409 if blocked else 200), result.text
    assert len(calls) == (1 if blocked else 2)
    assert (
        dict(
            conn.execute(
                "SELECT * FROM provider_usage_requests WHERE call_id=?",
                (original["call_id"],),
            ).fetchone()
        )
        == original
    )
    assert (
        dict(
            conn.execute(
                "SELECT * FROM provider_response_checkpoints WHERE call_id=?",
                (original["call_id"],),
            ).fetchone()
        )
        == response
    )
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["approval_id"]
        == approval
    )
    if not blocked:
        assert (
            deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
            == "executed"
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM experiment_retrieval_snapshots"
            ).fetchone()[0]
            == 1
        )


@pytest.mark.parametrize("retention", ["page_session", "until_expiry"])
@pytest.mark.parametrize("path", ["step", "tick", "command", "worker", "runtime"])
def test_only_the_signed_connection_owner_can_execute_session_runs(
    session_api, monkeypatch, retention, path
):
    client, deps, connection, run, _ = _new_session_run(
        session_api, retention=retention
    )
    for route in (agent_runs_control, agent_runs_commands):
        monkeypatch.setitem(app.dependency_overrides, route._deps, lambda: deps)
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    approve_first(client, run, action)
    calls = []

    def post(url, **kwargs):
        calls.append(kwargs)
        assert kwargs["headers"]["Authorization"] == "Bearer " + KEY
        connection[2][0] += Decimal("0.001")
        data = paid(charge="0.001", identity=f"gen-owner-{len(calls)}")
        data["choices"][0]["message"]["content"] = (
            json.dumps(
                {
                    "products": [
                        {
                            "name": "Running shoe",
                            "source_url": "https://example.com/shoe",
                            "summary": "Training shoe",
                        }
                    ]
                }
            )
            if len(calls) == 1
            else "0.8"
        )
        return SimpleNamespace(status_code=200, json=lambda **_: data)

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", post)
    if retention == "until_expiry":
        connection[1][0] += 121
    before = _execution_evidence()
    selectors = {"client_id": OWNER[0], "user_id": OWNER[1].removeprefix("human:")}
    if path == "runtime":
        for owner in (
            None,
            ("another-tenant", *OWNER[1:]),
            (OWNER[0], "human:another-user", OWNER[2]),
            *(((*OWNER[:2], "another-login"),) if retention == "page_session" else ()),
        ):
            with pytest.raises(AgentRuntimeError, match="authenticated provider"):
                default_runtime(deps).step_once(
                    run_id=run["id"], user_id=selectors["user_id"], provider_owner=owner
                )
    elif path == "worker":
        result = default_worker(deps).tick_client(**selectors)
        assert result["steps_executed_total"] == 0
        assert result["runs_considered"] == 0 and result["results"] == []
    else:
        url = (
            f"/agent-runs/{run['id']}/step"
            if path == "step"
            else "/agent-runs/tick"
            if path == "tick"
            else f"/agent-runs/{run['id']}/commands"
        )
        response = client.post(
            url,
            json={
                **selectors,
                # Self-asserting the correct tuple in a legacy body grants nothing.
                "provider_owner": list(OWNER),
                **({"command_type": "step"} if path == "command" else {}),
            },
        )
        if path == "tick":
            assert response.status_code == 200, response.text
            assert response.json()["steps_executed_total"] == 0
            assert response.json()["runs_considered"] == 0
            assert response.json()["results"] == []
        else:
            assert response.status_code in {400, 409}, response.text
            assert "authenticated provider" in response.text
    assert not calls and _execution_evidence() == before
    payload = {"operation": "step", "run_id": run["id"], "action_id": action["id"]}
    if retention == "page_session":
        body, headers = signed(payload, owner=(*OWNER[:2], "another-login"))
        assert (
            client.post("/provider-sessions", content=body, headers=headers).status_code
            == 409
        )
        assert not calls and _execution_evidence() == before
    # Retained access accepts the same verified human's fresh login, while the
    # legacy page-session contract still requires the initiating login.
    owner = (*OWNER[:2], "another-login") if retention == "until_expiry" else OWNER
    body, headers = signed(payload, owner=owner)
    result = client.post("/provider-sessions", content=body, headers=headers)
    assert result.status_code == 200, result.text
    assert len(calls) == 2
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "executed"
    )


def _execution_evidence():
    return {
        table: [tuple(r) for r in get_connection().execute(f"SELECT * FROM {table}")]
        for table in (
            "agent_runs",
            "agent_actions",
            "approval_effect_executions",
            "provider_budget_declarations",
            "provider_usage_requests",
            "provider_response_checkpoints",
            "provider_checkpoint_waits",
        )
    }


@pytest.mark.parametrize("pending", ["until_expiry"], indirect=True)
def test_checkpoint_continuation_without_connection_owner_cannot_consume_saved_work(
    pending,
):
    _, deps, connection, run, action, calls, state = pending
    connection[1][0] += 121
    connection[2][0] = Decimal("0.001")
    before = _execution_evidence()
    for owner in (
        None,
        ("another-tenant", *OWNER[1:]),
        (OWNER[0], "human:another-user", OWNER[2]),
    ):
        with pytest.raises(AgentRuntimeError, match="authenticated provider"):
            default_runtime(deps).step_once(
                run_id=run["id"],
                user_id=OWNER[1].removeprefix("human:"),
                expected_action_id=action["id"],
                checkpoint_digest=state["checkpoint_digest"],
                provider_owner=owner,
            )
        assert len(calls) == 1 and _execution_evidence() == before


@pytest.mark.parametrize("path", ["worker", "scheduler", "tick"])
def test_session_run_cannot_starve_a_limited_mixed_worker_queue(
    session_api, monkeypatch, path
):
    client, deps, connection, session_run, _ = _new_session_run(
        session_api, retention="until_expiry"
    )
    monkeypatch.setitem(
        app.dependency_overrides, agent_runs_control._deps, lambda: deps
    )
    session_action = deps.agent_actions.list_agent_actions(
        agent_run_id=session_run["id"]
    )[0]
    session_run = default_runtime(deps).start_run(run_id=session_run["id"]).run
    approve_first(client, session_run, session_action)
    connection[1][0] += 121
    conn = get_connection()
    platform_actions = []
    for index in range(3):
        created = confirm(
            client, prepare(client, experiment_id=session_run["experiment_id"]).json()
        )
        assert created.status_code == 200, created.text
        run = deps.agent_runs.get_agent_run(run_id=created.json()["run_id"])
        assert run["objective"].get("provider_connection") is None
        run = default_runtime(deps).start_run(run_id=run["id"]).run
        action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
        approve_first(client, run, action)
        platform_actions.append(action)
        conn.execute(
            "UPDATE agent_runs SET updated_at=? WHERE id=?",
            (f"2001-01-0{index + 1}", run["id"]),
        )
        conn.commit()
    conn.execute(
        "UPDATE agent_runs SET updated_at='2000-01-01' WHERE id=?", (session_run["id"],)
    )
    conn.commit()
    original_run = deps.agent_runs.get_agent_run(run_id=session_run["id"])
    original_action = deps.agent_actions.get_agent_action(
        action_id=session_action["id"]
    )
    assert (
        deps.agent_runs.list_runnable_agent_runs(client_id=OWNER[0], limit=1)[0]["id"]
        == session_run["id"]
    )
    calls = []

    def execute(**kwargs):
        calls.append(kwargs)
        return {"snapshot_version": 1, "status": "frozen"}

    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability", execute
    )
    selectors = {"client_id": OWNER[0], "user_id": OWNER[1].removeprefix("human:")}
    for index in range(3):
        if path == "tick":
            response = client.post(
                "/agent-runs/tick",
                json={**selectors, "max_runs": 1, "max_steps_per_run": 1},
            )
            assert response.status_code == 200, response.text
            result = response.json()
        elif path == "scheduler":
            result = AgentRuntimeSchedulerService(deps=deps).run_once(
                **selectors, max_runs_per_client=1, max_steps_per_run=1
            )
        else:
            result = default_worker(deps).tick_client(
                **selectors, max_runs=1, max_steps_per_run=1
            )
        assert result["steps_executed_total"] == 1, result
        assert len(calls) == index + 1
        assert (
            deps.agent_actions.get_agent_action(
                action_id=platform_actions[index]["id"]
            )["status"]
            == "executed"
        )
        assert deps.agent_runs.get_agent_run(run_id=session_run["id"]) == original_run
        assert (
            deps.agent_actions.get_agent_action(action_id=session_action["id"])
            == original_action
        )
    assert connection[0].state(owner=OWNER)["connected"]
    assert not conn.execute("SELECT 1 FROM provider_usage_requests").fetchone()


def test_tick_checks_external_agent_authority_on_the_filtered_window(
    session_api, monkeypatch
):
    client, deps, _, session, _ = _new_session_run(
        session_api, retention="until_expiry"
    )
    session = default_runtime(deps).start_run(run_id=session["id"]).run
    monkeypatch.setitem(
        app.dependency_overrides, agent_runs_control._deps, lambda: deps
    )
    external = deps.agent_runs.create_agent_run(
        client_id=OWNER[0],
        brand_id=None,
        product_id=None,
        experiment_id=None,
        objective={},
        allowed_capabilities=[],
        capability_versions={},
        budgets={},
        approval_policy={},
        requires_approval=True,
        run_mode="auto_execute_safe",
        state="battery_ready",
        status="running",
        principal_type="external_agent",
        principal_id="external:queue-agent",
    )
    conn = get_connection()
    conn.execute(
        "UPDATE agent_runs SET updated_at='2000-01-01' WHERE id=?", (session["id"],)
    )
    conn.execute(
        "UPDATE agent_runs SET updated_at='2001-01-01' WHERE id=?", (external["id"],)
    )
    conn.commit()
    assert (
        deps.agent_runs.list_runnable_agent_runs(client_id=OWNER[0], limit=1)[0]["id"]
        == session["id"]
    )
    before = _execution_evidence()
    response = client.post(
        "/agent-runs/tick",
        json={
            "client_id": OWNER[0],
            "user_id": OWNER[1].removeprefix("human:"),
            "max_runs": 1,
        },
    )
    assert response.status_code == 403, response.text
    assert response.json()["detail"] == "admin access required"
    assert _execution_evidence() == before

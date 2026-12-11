"""Session credentials cannot become ambient authority or durable secrets."""

import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
import hashlib
import hmac
import json
from threading import Event
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

from api.composition import default_deps
from api.main import app
from api.routes import operator_workspace
from api.runtime_composition import default_runtime
from application.services.agent_runtime.runtime import AgentRuntimeError
from application.services.provider_connections import require_run_provider
from infrastructure.db.core.connection import get_connection
from infrastructure.llm import session_connections as memory
from shared.llm.clients.openrouter import OpenRouterConfig, OpenRouterLLMClient
from shared.llm.session_scope import session_provider_scope
from tests.modules.test_operator_workspace import (
    workspace_api as workspace_api,
    experiment,
    confirm,
)
from tests.modules.test_phase2_pilot_recovery import approve_first, supervised_run
from tests.modules.test_provider_budget_evidence import snapshot, paid
from tests.test_operator_conversation_api import TENANT, USER, _headers


SECRET = "operator-command-bff-test-secret-at-least-32"
KEY = "sk-or-v1-" + "a" * 64
FINGERPRINT = hashlib.sha256(KEY.encode()).hexdigest()
OWNER = (TENANT, "human:" + USER, "clerk-session-one")
MODELS = [
    {
        "id": "provider/first",
        "name": "First",
        "prompt_price": "0.000001",
        "completion_price": "0.000002",
    },
    {
        "id": "provider/second",
        "name": "Second",
        "prompt_price": "0",
        "completion_price": "0",
    },
]


@pytest.fixture
def store(monkeypatch):
    clock = [time.time()]
    manager = memory.SessionConnections(clock=lambda: clock[0], schedule=False)
    usage = [Decimal(0)]

    def metadata(key):
        assert key == KEY
        return snapshot(
            usage=str(usage[0]),
            credential_fingerprint=FINGERPRINT,
            include_byok_in_limit=False,
        )

    monkeypatch.setattr(memory, "exchange_code", lambda *args: KEY)
    monkeypatch.setattr(memory, "read_key_budget", metadata)
    monkeypatch.setattr(memory, "read_models", lambda key: MODELS)
    monkeypatch.setattr(
        "infrastructure.llm.provider_accounting.read_key_budget", metadata
    )
    monkeypatch.setattr("shared.llm.clients.openrouter.read_key_budget", metadata)
    return manager, clock, usage


def connect(store, owner=OWNER, *, retention="page_session"):
    manager = store[0]
    start = manager.begin(
        owner=owner,
        callback="http://localhost:3091/api/ai-providers/callback",
        ceiling="5",
        retention=retention,
    )
    query = parse_qs(urlparse(start["authorization_url"]).query)
    result = manager.complete(
        owner=owner, state=query["state"][0], code="one-time-code"
    )
    manager.select(owner=owner, model="provider/first")
    return result, query


def signed(payload, *, owner=OWNER, **changes):
    body = json.dumps(payload, separators=(",", ":"))
    now = int(time.time())
    claims = {
        "aud": "provider-session.v1",
        "sub": owner[1].removeprefix("human:"),
        "tenant": owner[0],
        "sid": owner[2],
        "op": payload["operation"],
        "body_hash": hashlib.sha256(body.encode()).hexdigest(),
        "iat": now,
        "exp": now + 30,
        "nonce": "unique-request",
        **changes,
    }
    encoded = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    token = (
        encoded
        + "."
        + hmac.new(SECRET.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    )
    return body, {"X-Provider-Session-Assertion": token}


@pytest.fixture
def session_api(workspace_api, store, monkeypatch):
    client, deps = workspace_api
    deps = replace(deps, session_providers=store[0])
    monkeypatch.setenv("OPERATOR_COMMAND_BFF_SIGNING_SECRET", SECRET)
    from shared.config.env import get_settings

    get_settings.cache_clear()
    app.dependency_overrides[default_deps] = lambda: deps
    app.dependency_overrides[operator_workspace._deps] = lambda: deps
    return client, deps, store


@pytest.mark.parametrize("retention", ["page_session", "until_expiry"])
def test_pkce_state_is_one_time_owner_bound_and_never_returns_a_secret(
    store, retention
):
    manager = store[0]
    start = manager.begin(
        owner=OWNER,
        callback="http://localhost/callback",
        ceiling="5",
        retention=retention,
    )
    query = parse_qs(urlparse(start["authorization_url"]).query)
    pending = manager._pending[query["state"][0]]
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(pending["verifier"].encode()).digest())
        .decode()
        .rstrip("=")
    )
    assert query["code_challenge"] == [challenge]
    assert query["code_challenge_method"] == ["S256"]
    assert query["expiration"] == ["1-hour"] and query["limit"] == ["5"]
    assert pending["verifier"] not in start["authorization_url"]
    with pytest.raises(ValueError):
        manager.complete(
            owner=(*OWNER[:2], "another-sign-in"), state=query["state"][0], code="code"
        )
    result = manager.complete(owner=OWNER, state=query["state"][0], code="code")
    assert KEY not in json.dumps(result)
    assert pending["verifier"] not in json.dumps(result)
    with pytest.raises(ValueError):
        manager.complete(owner=OWNER, state=query["state"][0], code="code")


@pytest.mark.parametrize("which", ["user", "tenant", "sign-in"])
def test_connection_and_model_selection_are_owner_scoped(store, which):
    result, _ = connect(store)
    owner = list(OWNER)
    owner[{"tenant": 0, "user": 1, "sign-in": 2}[which]] = "other"
    assert store[0].state(owner=tuple(owner)) == {"connected": False}
    with pytest.raises(ValueError):
        store[0].select(owner=tuple(owner), model="provider/first")
    with pytest.raises(ValueError):
        store[0].binding(owner=tuple(owner), identity=result["connection_id"])


@pytest.mark.parametrize("seconds", [121, 3601])
def test_expiry_discards_the_key_and_does_not_renew_it(store, seconds):
    result, _ = connect(store)
    connection = store[0]._connections[result["connection_id"]]
    store[1][0] += seconds
    assert store[0].state(owner=OWNER) == {"connected": False}
    assert connection.key == ""
    with pytest.raises(ValueError):
        store[0].heartbeat(owner=OWNER)


def test_heartbeat_cannot_expand_hard_expiry_and_restart_loses_access(store):
    result, _ = connect(store)
    expiry = result["expires_at"]
    for _ in range(35):
        store[1][0] += 100
        assert store[0].heartbeat(owner=OWNER)["expires_at"] == expiry
    assert memory.SessionConnections(schedule=False).state(owner=OWNER) == {
        "connected": False
    }
    store[1][0] += 101
    assert store[0].state(owner=OWNER) == {"connected": False}


def test_logout_revocation_only_capability_cannot_read_or_revoke_a_replacement(store):
    first, _ = connect(store)
    store[0].forget(identity=first["connection_id"], token="wrong-token")
    assert store[0].state(owner=OWNER)["connected"]
    second, _ = connect(store)
    store[0].forget(identity=first["connection_id"], token=first["disconnect_token"])
    assert store[0].state(owner=OWNER)["connection_id"] == second["connection_id"]
    store[0].forget(identity=second["connection_id"], token=second["disconnect_token"])
    assert store[0].state(owner=OWNER) == {"connected": False}


@pytest.mark.parametrize("cancel", ["disconnect", "replace"])
def test_late_oauth_exchange_cannot_restore_a_canceled_connection(
    store, monkeypatch, cancel
):
    manager = store[0]
    entered, release = Event(), Event()

    def exchange(*args):
        entered.set()
        assert release.wait(5)
        return KEY

    monkeypatch.setattr(memory, "exchange_code", exchange)
    start = manager.begin(
        owner=OWNER, callback="http://localhost/callback", ceiling="5"
    )
    state = parse_qs(urlparse(start["authorization_url"]).query)["state"][0]
    with ThreadPoolExecutor(1) as pool:
        result = pool.submit(manager.complete, owner=OWNER, state=state, code="code")
        assert entered.wait(5)
        if cancel == "disconnect":
            manager.disconnect(owner=OWNER)
        else:
            manager.begin(
                owner=OWNER, callback="http://localhost/callback", ceiling="5"
            )
        release.set()
        with pytest.raises(ValueError):
            result.result()
    assert manager.state(owner=OWNER) == {"connected": False}


@pytest.mark.parametrize("ceiling", ["0", "-1", "NaN", "101", "0.001"])
def test_invalid_demo_caps_cannot_begin_authorization(store, ceiling):
    with pytest.raises(ValueError):
        store[0].begin(
            owner=OWNER, callback="http://localhost/callback", ceiling=ceiling
        )
    assert not store[0]._pending


def test_unknown_model_cannot_replace_a_reviewed_model(store):
    result, _ = connect(store)
    binding = store[0].binding(owner=OWNER, identity=result["connection_id"])
    store[0].select(owner=OWNER, model="provider/second")
    assert (
        store[0].credentials(
            tenant_id=OWNER[0], principal_id=OWNER[1], binding=binding
        )["model"]
        == "provider/first"
    )
    with pytest.raises(ValueError):
        store[0].select(owner=OWNER, model="https://attacker/model")


@pytest.mark.parametrize(
    "change",
    [
        {"aud": "operator-workspace-api"},
        {"op": "select"},
        {"body_hash": "0" * 64},
        {"exp": 1},
        {"iat": True},
    ],
)
def test_signed_provider_boundary_rejects_substitution(session_api, change):
    client, _, _ = session_api
    body, headers = signed({"operation": "state"}, **change)
    assert (
        client.post("/provider-sessions", content=body, headers=headers).status_code
        == 401
    )


def test_provider_endpoint_requires_auth_and_does_not_echo_invalid_inputs(session_api):
    client, _, _ = session_api
    response = client.post("/provider-sessions", json={"operation": "state"})
    assert response.status_code == 401
    for body in (
        {"operation": "state", "api_key": KEY},
        {"operation": KEY},
        {"operation": "select", "model": {"private": KEY}},
    ):
        response = client.post("/provider-sessions", json=body)
        assert response.status_code == 400 and KEY not in response.text
    assert client.post("/provider-sessions", content="x" * 9000).status_code == 400


def test_oauth_callback_tenant_is_in_the_path_not_a_discardable_query(session_api):
    client, _, _ = session_api
    body, headers = signed({"operation": "begin", "ceiling": "5"})
    response = client.post("/provider-sessions", content=body, headers=headers)
    assert response.status_code == 200, response.text
    query = parse_qs(urlparse(response.json()["authorization_url"]).query)
    callback = urlparse(query["callback_url"][0])
    assert callback.path.endswith("/api/ai-providers/callback/" + TENANT)
    assert not callback.query
    assert query["code_challenge_method"] == ["S256"]
    assert query["state"] and query["limit"] == ["5"]


def _new_session_run(session_api, *, retention="page_session"):
    client, deps, store = session_api
    connected, _ = connect(store, retention=retention)
    experiment(deps)
    # The bind digest covers only the opaque reference, not the workspace body.
    raw = json.dumps(
        {"connection_id": connected["connection_id"]}, separators=(",", ":")
    )
    _, provider_header = signed(
        {"operation": "bind"}, body_hash=hashlib.sha256(raw.encode()).hexdigest()
    )
    response = client.post(
        "/conversation/operator/workspaces/message",
        headers={**_headers(), **provider_header},
        json={
            "client_id": TENANT,
            "message": "Improve commerce performance",
            "provider_connection_id": connected["connection_id"],
        },
    )
    assert response.status_code == 200, response.text
    prepared = response.json()
    response = confirm(client, prepared)
    assert response.status_code == 200, response.text
    run = deps.agent_runs.get_agent_run(run_id=response.json()["run_id"])
    return client, deps, store, run, prepared


def test_new_run_pins_model_and_enrolls_without_persisting_a_key(session_api):
    _, deps, store, run, prepared = _new_session_run(session_api)
    binding = run["objective"]["provider_connection"]
    assert binding["model"] == "provider/first" and binding["ceiling"] == "5"
    actions = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])
    validation = next(
        a for a in actions if a["capability_name"] == "request_synthetic_validation"
    )
    assert validation["inputs"]["model"] == "provider/first"
    assert all(a["status"] == "proposed" for a in actions)
    declaration = deps.provider_usage.get_budget_declaration(
        tenant_id=TENANT, workflow_id=run["id"]
    )
    assert (
        declaration["credential_fingerprint"] == FINGERPRINT
        and declaration["ceiling"] == "5"
    )
    assert KEY not in json.dumps(prepared)
    for table in (
        "agent_runs",
        "operator_run_creation_proposals",
        "provider_budget_declarations",
        "turns",
    ):
        assert KEY not in json.dumps(
            [tuple(row) for row in get_connection().execute(f"SELECT * FROM {table}")],
            default=str,
        )
    store[0].select(owner=OWNER, model="provider/second")
    assert require_run_provider(deps, run)["model"] == "provider/first"


def test_expired_connection_blocks_before_claim_or_approval_consumption(session_api):
    client, deps, store, run, _ = _new_session_run(session_api)
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    approve_first(client, run, action)
    store[1][0] += 121
    with pytest.raises(AgentRuntimeError):
        default_runtime(deps).step_once(
            run_id=run["id"], user_id=USER, provider_owner=OWNER
        )
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "approved"
    )
    assert (
        not get_connection()
        .execute("SELECT 1 FROM approval_effect_executions")
        .fetchone()
    )


def test_session_runtime_uses_pinned_credentials_and_keeps_receipts(
    session_api, monkeypatch
):
    client, deps, store, run, _ = _new_session_run(session_api)
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    approve_first(client, run, action)
    calls = []
    # An already-cached platform client cannot retain its old credential/model.
    cached = OpenRouterLLMClient(
        OpenRouterConfig(api_key="platform-key", model="platform/model")
    )

    def post(url, **kw):
        calls.append(kw)
        assert kw["headers"]["Authorization"] == "Bearer " + KEY
        assert kw["json"]["model"] == "provider/first"
        store[2][0] += Decimal("0.125")
        return SimpleNamespace(status_code=200, json=lambda **kw: paid())

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", post)

    def capability(**kw):
        from domain.commerce.research_context import product_research_context
        from shared.llm.response_checkpoint import response_checkpoint

        product = deps.clients.get_product_for_client(
            client_id=run["client_id"],
            product_id=deps.experiments.get_experiment(
                run["experiment_id"], client_id=run["client_id"]
            )["product_id"],
        )
        context = product_research_context(product)
        # The test capability commits the same context as the real runner.
        response_checkpoint().pin_research_context(context)
        cached.generate(context)
        return {"snapshot_version": 1, "status": "frozen"}

    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability", capability
    )
    payload = {"operation": "step", "run_id": run["id"], "action_id": action["id"]}
    body, headers = signed(payload)
    response = client.post("/provider-sessions", content=body, headers=headers)
    assert response.status_code == 200, response.text
    assert len(calls) == 1
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "executed"
    )
    assert (
        get_connection()
        .execute("SELECT count(*) FROM provider_usage_requests")
        .fetchone()[0]
        == 1
    )
    assert (
        client.post("/provider-sessions", content=body, headers=headers).status_code
        == 409
    )
    assert len(calls) == 1


def test_legacy_run_is_not_rebound_when_a_session_is_connected(
    session_api, monkeypatch
):
    client, deps, store = session_api
    _, _, run, action = supervised_run((client, deps))
    connect(store, retention="until_expiry")
    store[1][0] += 121
    assert require_run_provider(deps, run) is None
    assert (
        deps.provider_usage.get_budget_declaration(
            tenant_id=TENANT, workflow_id=run["id"]
        )
        is None
    )
    from api.routes import agent_runs_control

    monkeypatch.setitem(
        app.dependency_overrides, agent_runs_control._deps, lambda: deps
    )
    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability",
        lambda **kw: {"snapshot_version": 1, "status": "frozen"},
    )
    approve_first(client, run, action)
    response = client.post(
        f"/agent-runs/{run['id']}/step", json={"client_id": TENANT, "user_id": USER}
    )
    assert response.status_code == 200, response.text
    assert response.json()["action"]["status"] == "executed"
    assert store[0].state(owner=OWNER)["connected"]
    assert (
        not get_connection().execute("SELECT 1 FROM provider_usage_requests").fetchone()
    )


def test_context_does_not_leak_between_requests_or_expose_key_in_repr():
    client = OpenRouterLLMClient(
        OpenRouterConfig(api_key="old-private", model="old/model")
    )
    assert "old-private" not in repr(client.config)
    with session_provider_scope(lambda: {"api_key": KEY, "model": "provider/first"}):
        from shared.llm.clients import get_llm_client

        with pytest.raises(ValueError):
            get_llm_client("openai")
    assert client.config.api_key == "old-private" and client.config.model == "old/model"


@pytest.mark.parametrize(
    "mutation", ["remove", "model", "connection", "fingerprint", "ceiling"]
)
def test_mutable_run_cannot_replace_immutable_reviewed_connection(
    session_api, mutation
):
    _, deps, _, run, _ = _new_session_run(session_api)
    objective = json.loads(json.dumps(run["objective"]))
    if mutation == "remove":
        objective.pop("provider_connection")
    else:
        field, value = {
            "model": ("model", "provider/second"),
            "connection": ("connection_id", "b" * 43),
            "fingerprint": ("credential_fingerprint", "b" * 64),
            "ceiling": ("ceiling", "10"),
        }[mutation]
        objective["provider_connection"][field] = value
    with pytest.raises(ValueError, match="immutable creation"):
        require_run_provider(deps, {**run, "objective": objective})


@pytest.mark.parametrize("retention", ["page_session", "until_expiry"])
def test_disconnect_between_calls_prevents_fallback_to_cached_platform_key(
    store, monkeypatch, retention
):
    connected, _ = connect(store, retention=retention)
    binding = store[0].binding(owner=OWNER, identity=connected["connection_id"])
    client = OpenRouterLLMClient(OpenRouterConfig(api_key="platform-key"))
    sent = []
    monkeypatch.setattr(
        "shared.llm.clients.openrouter.requests.post", lambda *a, **kw: sent.append(kw)
    )
    with session_provider_scope(
        lambda: store[0].credentials(
            tenant_id=OWNER[0], principal_id=OWNER[1], binding=binding
        )
    ):
        store[0].disconnect(owner=OWNER)
        with pytest.raises(ValueError):
            client.generate("private prompt")
    assert not sent


@pytest.mark.parametrize("failure", ["redirect", "oversize", "malformed", "exception"])
def test_oauth_transport_bounds_and_sanitizes_errors(monkeypatch, failure):
    from shared.llm import openrouter_session as transport

    closed = []
    response = SimpleNamespace(
        status_code=302 if failure == "redirect" else 200,
        iter_content=lambda **kw: [
            b"x" * 65537 if failure == "oversize" else KEY.encode()
        ],
        close=lambda: closed.append(True),
    )

    def request(*a, **kw):
        assert a[1] == "https://openrouter.ai/api/v1/auth/keys"
        assert kw["allow_redirects"] is False and kw["stream"] is True
        if failure == "exception":
            raise RuntimeError(KEY)
        return response

    monkeypatch.setattr(transport.requests, "request", request)
    with pytest.raises(ValueError) as error:
        transport.exchange_code("private-code", "private-verifier")
    assert KEY not in str(error.value) and "private-code" not in str(error.value)
    assert error.value.__suppress_context__
    assert bool(closed) == (failure != "exception")


def test_catalog_rejects_nontext_and_malformed_models_and_excludes_untrusted_fields(
    monkeypatch,
):
    from shared.llm import openrouter_session as transport

    row = {
        "id": "provider/text",
        "name": "Text",
        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
        "pricing": {"prompt": "0", "completion": "0"},
        "description": KEY,
    }
    malformed = [
        None,
        "text",
        {},
        {"input_modalities": None},
        {"input_modalities": ["text"], "output_modalities": ["image"]},
    ]
    monkeypatch.setattr(
        transport,
        "_json_request",
        lambda *a, **kw: {
            "data": [
                row,
                *[
                    {**row, "id": "bad/" + str(i), "architecture": value}
                    for i, value in enumerate(malformed)
                ],
            ]
        },
    )
    models = transport.read_models(KEY)
    assert models == [
        {
            "id": "provider/text",
            "name": "Text",
            "prompt_price": "0",
            "completion_price": "0",
        }
    ]
    assert KEY not in json.dumps(models)


def test_exact_step_id_cannot_claim_a_different_approved_action(session_api):
    from application.services.agent_runtime.runtime.action_claims import (
        claim_next_approved_action,
    )

    client, deps, _, run, _ = _new_session_run(session_api)
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    approve_first(client, run, action)
    assert (
        claim_next_approved_action(
            deps=deps, run_id=run["id"], expected_action_id="another-action"
        )
        is None
    )
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "approved"
    )


@pytest.mark.parametrize("retention", ["page_session", "until_expiry"])
def test_revocation_during_budget_read_stops_dispatch(
    session_api, monkeypatch, retention
):
    from shared.provider_usage import observe_provider_usage

    _, deps, store, run, _ = _new_session_run(session_api, retention=retention)
    from application.services.provider_connections import run_provider_scope

    events, calls = [], []

    def observed(kind, **payload):
        events.append(kind)
        if kind == "start":
            store[0].disconnect(owner=OWNER)

    monkeypatch.setattr(
        "shared.llm.clients.openrouter.requests.post", lambda *a, **kw: calls.append(kw)
    )
    with run_provider_scope(deps, run), observe_provider_usage(observed):
        with pytest.raises(ValueError):
            OpenRouterLLMClient().generate("prompt")
    assert not calls and events == ["start", "settle"]


def test_used_connection_cannot_prepare_a_second_run(session_api):
    client, _, store, _, _ = _new_session_run(session_api)
    identity = store[0].state(owner=OWNER)["connection_id"]
    raw = json.dumps({"connection_id": identity}, separators=(",", ":"))
    _, headers = signed(
        {"operation": "bind"}, body_hash=hashlib.sha256(raw.encode()).hexdigest()
    )
    response = client.post(
        "/conversation/operator/workspaces/message",
        headers={**_headers(), **headers},
        json={
            "client_id": TENANT,
            "message": "Another objective",
            "provider_connection_id": identity,
        },
    )
    assert response.status_code == 409, response.text
    assert (
        get_connection().execute("SELECT count(*) FROM agent_runs").fetchone()[0] == 1
    )


def test_failed_budget_enrollment_can_retry_without_recreating_the_run(
    session_api, monkeypatch
):
    client, deps, _ = session_api
    from infrastructure.llm import provider_accounting

    metadata = provider_accounting.read_key_budget
    monkeypatch.setattr(
        provider_accounting,
        "read_key_budget",
        lambda key: (_ for _ in ()).throw(ValueError("Temporary provider failure")),
    )
    with pytest.raises(AssertionError, match="Temporary provider failure"):
        _new_session_run(session_api)
    rows = get_connection().execute("SELECT id FROM agent_runs").fetchall()
    assert len(rows) == 1
    run = deps.agent_runs.get_agent_run(run_id=rows[0][0])
    assert (
        deps.provider_usage.get_budget_declaration(
            tenant_id=TENANT, workflow_id=run["id"]
        )
        is None
    )
    with pytest.raises(AgentRuntimeError):
        default_runtime(deps).step_once(
            run_id=run["id"], user_id=USER, provider_owner=OWNER
        )
    monkeypatch.setattr(provider_accounting, "read_key_budget", metadata)
    body, headers = signed({"operation": "enroll", "run_id": run["id"]})
    response = client.post("/provider-sessions", content=body, headers=headers)
    assert response.status_code == 200, response.text
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    approve_first(client, run, action)
    monkeypatch.setattr(
        "application.services.agent_runtime.runtime.execute_capability",
        lambda **kw: {"snapshot_version": 1, "status": "frozen"},
    )
    body, headers = signed(
        {"operation": "step", "run_id": run["id"], "action_id": action["id"]}
    )
    response = client.post("/provider-sessions", content=body, headers=headers)
    assert response.status_code == 200, response.text
    assert (
        deps.provider_usage.get_budget_declaration(
            tenant_id=TENANT, workflow_id=run["id"]
        )["ceiling"]
        == "5"
    )
    assert (
        get_connection().execute("SELECT count(*) FROM agent_runs").fetchone()[0] == 1
    )

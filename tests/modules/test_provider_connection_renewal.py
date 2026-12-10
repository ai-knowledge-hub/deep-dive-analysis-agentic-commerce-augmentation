"""A saved run outlives credentials; access renewal never replays or approves work."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import sqlite3
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

from infrastructure.db.core.connection import get_connection
from infrastructure.llm import session_connections as memory
from tests.modules.test_operator_workspace import workspace_api as workspace_api
from tests.modules.test_provider_checkpoint_recovery import (
    pending as checkpoint_pending,
    operation,
)
from tests.modules.test_phase2_pilot_recovery import approve_first
from tests.modules.test_provider_budget_evidence import snapshot, paid
from tests.modules.test_session_provider_connections import (
    KEY,
    OWNER,
    _new_session_run,
    session_api as session_api,
    signed,
    store as store,
)

NEW_KEY = "sk-or-v1-" + "c" * 64


class Later(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime.now(timezone.utc) + timedelta(hours=2)


@pytest.fixture
def between_actions(session_api, monkeypatch, request):
    # Embedding availability is outside the renewal contract. Exercise the
    # production keyword fallback rather than downloading an optional model.
    def unavailable(*args, **kwargs):
        raise RuntimeError("Offline acceptance: embeddings unavailable")

    monkeypatch.setattr("infrastructure.llm.embeddings.embed_batch", unavailable)
    monkeypatch.setattr(
        "infrastructure.llm.embeddings.embedding_available", lambda: False
    )
    monkeypatch.setattr(
        "shared.llm.embeddings.LocalEmbeddingProvider._ensure_initialized", unavailable
    )
    monkeypatch.setattr(
        "shared.llm.embeddings.GeminiEmbeddingProvider._ensure_initialized", unavailable
    )
    connection = session_api[2]
    expiry = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    usage = {KEY: connection[2], NEW_KEY: [Decimal(0)]}

    def metadata(key):
        cap = Decimal("5") if key == KEY else Decimal("4.99")
        return snapshot(
            usage=str(usage[key][0]),
            limit=str(cap),
            limit_remaining=str(cap - usage[key][0]),
            credential_fingerprint=hashlib.sha256(key.encode()).hexdigest(),
            include_byok_in_limit=False,
            expires_at=expiry
            if key == KEY
            else (datetime.now(timezone.utc) + timedelta(hours=4)).isoformat(),
        )

    # A real provider reports a fixed expiry, rather than extending it on reads.
    new_expiry = (datetime.now(timezone.utc) + timedelta(hours=4)).isoformat()
    original_metadata = metadata

    def fixed_metadata(key):
        return {
            **original_metadata(key),
            "expires_at": expiry if key == KEY else new_expiry,
        }

    for path in (
        "infrastructure.llm.session_connections.read_key_budget",
        "infrastructure.llm.provider_accounting.read_key_budget",
        "shared.llm.clients.openrouter.read_key_budget",
    ):
        monkeypatch.setattr(path, fixed_metadata)
    result = checkpoint_pending.__wrapped__(session_api, monkeypatch, request)
    client, deps, connection, run, action, calls, state = result
    if getattr(request, "param", None) == "crash_before_release":
        # Leave the real lease behind at the receipt/step-finally boundary.
        # All capability, receipt and completion commits still run normally.
        release = deps.agent_runs.release_run_lock

        def crash_once(**kwargs):
            monkeypatch.setattr(deps.agent_runs, "release_run_lock", release)
            return False

        monkeypatch.setattr(deps.agent_runs, "release_run_lock", crash_once)
    connection[2][0] = Decimal("0.001")
    finished = operation(
        client, run, action, "continue", checkpoint_digest=state["checkpoint_digest"]
    )
    assert finished.status_code == 200, finished.text
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "executed"
    )
    assert len(calls) == 2
    next_action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[1]
    # A genuine process-local connection loss, retaining only durable state.
    deps.set_database_path(
        get_connection().execute("PRAGMA database_list").fetchone()[2]
    )
    connection[0].disconnect(owner=OWNER)
    manager = memory.SessionConnections(schedule=False)
    object.__setattr__(deps, "session_providers", manager)
    monkeypatch.setattr(memory, "exchange_code", lambda *args: NEW_KEY)
    started = manager.begin(
        owner=OWNER,
        callback="http://localhost/callback",
        ceiling="4.99",
        retention="until_expiry",
    )
    oauth_state = parse_qs(urlparse(started["authorization_url"]).query)["state"][0]
    manager.complete(owner=OWNER, state=oauth_state, code="fresh")
    manager.select(owner=OWNER, model="provider/first")

    def resumed_post(url, **kwargs):
        assert kwargs["headers"]["Authorization"] == "Bearer " + NEW_KEY
        calls.append(kwargs["json"])
        usage[NEW_KEY][0] += Decimal("0.001")
        data = paid(charge="0.001", identity=f"gen-renewed-{len(calls)}")
        data["choices"][0]["message"]["content"] = "{}"
        return SimpleNamespace(status_code=200, json=lambda **_: data)

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", resumed_post)
    for path in (
        "infrastructure.db.agent.provider_reauthorization.datetime",
        "infrastructure.db.agent.provider_recovery_funding.datetime",
        "infrastructure.db.agent.provider_connection_renewal.datetime",
    ):
        monkeypatch.setattr(path, Later)
    return client, deps, connection, run, next_action, calls, state


def expire_run_lease(run):
    conn = get_connection()
    conn.execute(
        "UPDATE agent_runs SET lock_expires_at=datetime('now','-1 second') WHERE id=?",
        (run["id"],),
    )
    conn.commit()


def prepare(result):
    response = operation(result[0], result[3], result[4], "prepare_connection_renewal")
    assert response.status_code == 200, response.text
    return response.json()


def confirm(result, review):
    return operation(
        result[0],
        result[3],
        result[4],
        "confirm_connection_renewal",
        proposal_id=review["proposal"]["proposal_id"],
        proposal_digest=review["proposal_digest"],
    )


@pytest.mark.parametrize("between_actions", ["crash_before_release"], indirect=True)
def test_crash_after_receipt_recovers_only_the_reviewed_expired_lease(between_actions):
    client, deps, _, run, action, calls, _ = between_actions
    conn = get_connection()
    abandoned = dict(
        conn.execute(
            "SELECT lock_token,lock_acquired_at,lock_expires_at FROM agent_runs WHERE id=?",
            (run["id"],),
        ).fetchone()
    )
    assert abandoned["lock_token"] is not None
    assert (
        operation(client, run, action, "prepare_connection_renewal").status_code == 409
    )
    assert (
        dict(
            conn.execute(
                "SELECT lock_token,lock_acquired_at,lock_expires_at FROM agent_runs WHERE id=?",
                (run["id"],),
            ).fetchone()
        )
        == abandoned
    )
    expire_run_lease(run)
    originals = {
        table: [
            tuple(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")
        ]
        for table in (
            "provider_usage_requests",
            "provider_usage_observations",
            "provider_response_checkpoints",
            "approval_records",
            "approval_effect_executions",
        )
    }
    state = deps.provider_usage.connection_renewal_state(
        tenant_id=OWNER[0], workflow_id=run["id"], principal_id=OWNER[1]
    )
    assert state["available"] is True
    review = prepare(between_actions)
    digest = review["proposal"]["state"]["expired_lease_digest"]
    assert digest and abandoned["lock_token"] not in str(review)
    assert (
        conn.execute(
            "SELECT lock_token FROM agent_runs WHERE id=?", (run["id"],)
        ).fetchone()[0]
        == abandoned["lock_token"]
    )
    assert confirm(between_actions, review).status_code == 200
    assert confirm(between_actions, review).status_code == 200
    assert tuple(
        conn.execute(
            "SELECT lock_token,lock_acquired_at,lock_expires_at FROM agent_runs WHERE id=?",
            (run["id"],),
        ).fetchone()
    ) == (None, None, None)
    for table, records in originals.items():
        assert [
            tuple(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")
        ] == records
    assert (
        conn.execute("SELECT count(*) FROM provider_connection_grants").fetchone()[0]
        == 1
    )
    event = next(
        event
        for event in deps.agent_events.list_agent_events(agent_run_id=run["id"])
        if event["event_type"] == "provider_connection_renewed"
    )
    assert event["anchors"]["recovered_expired_lease_digest"] == digest
    assert not deps.agent_runs.heartbeat_run_lock(
        run_id=run["id"], lock_token=abandoned["lock_token"]
    )
    assert operation(client, run, action).status_code == 409  # Still unapproved.
    assert len(calls) == 2
    assert deps.agent_runs.acquire_run_lock(run_id=run["id"], lock_token="new-owner")
    assert not deps.agent_runs.heartbeat_run_lock(
        run_id=run["id"], lock_token=abandoned["lock_token"]
    )
    assert not deps.agent_runs.release_run_lock(
        run_id=run["id"], lock_token=abandoned["lock_token"]
    )
    assert (
        conn.execute(
            "SELECT lock_token FROM agent_runs WHERE id=?", (run["id"],)
        ).fetchone()[0]
        == "new-owner"
    )


@pytest.mark.parametrize("expiry", [None, "invalid", "now", "0", "future"])
def test_missing_invalid_and_active_lease_deadlines_cannot_be_recovered(
    between_actions, expiry
):
    client, deps, _, run, action, calls, _ = between_actions
    assert deps.agent_runs.acquire_run_lock(
        run_id=run["id"], lock_token="unsettled-owner"
    )
    conn = get_connection()
    if expiry != "future":
        conn.execute(
            "UPDATE agent_runs SET lock_expires_at=? WHERE id=?", (expiry, run["id"])
        )
        conn.commit()
    assert (
        operation(client, run, action, "prepare_connection_renewal").status_code == 409
    )
    assert (
        conn.execute(
            "SELECT lock_token FROM agent_runs WHERE id=?", (run["id"],)
        ).fetchone()[0]
        == "unsettled-owner"
    )
    assert not conn.execute("SELECT 1 FROM provider_connection_grants").fetchone()
    assert len(calls) == 2


@pytest.mark.parametrize("new_owner_expired", [False, True])
def test_confirmation_cannot_clear_a_replacement_lease(
    between_actions, new_owner_expired
):
    client, deps, _, run, action, calls, _ = between_actions
    assert deps.agent_runs.acquire_run_lock(run_id=run["id"], lock_token="abandoned")
    expire_run_lease(run)
    review = prepare(between_actions)
    assert deps.agent_runs.acquire_run_lock(
        run_id=run["id"], lock_token="replacement-owner"
    )
    if new_owner_expired:
        expire_run_lease(run)
    denied = confirm(between_actions, review)
    assert denied.status_code == 409, denied.text
    conn = get_connection()
    assert (
        conn.execute(
            "SELECT lock_token FROM agent_runs WHERE id=?", (run["id"],)
        ).fetchone()[0]
        == "replacement-owner"
    )
    assert not conn.execute("SELECT 1 FROM provider_connection_grants").fetchone()
    assert len(calls) == 2


@pytest.mark.parametrize("unsafe", ["executing", "uncertain"])
def test_expired_lease_does_not_override_unsettled_work(checkpoint_pending, unsafe):
    client, deps, _, run, action, calls, _ = checkpoint_pending
    assert deps.agent_runs.acquire_run_lock(run_id=run["id"], lock_token="abandoned")
    expire_run_lease(run)
    conn = get_connection()
    if unsafe == "uncertain":
        conn.execute("UPDATE approval_effect_executions SET status='uncertain'")
        # A misleading action projection cannot hide an unresolved effect.
        conn.execute(
            "UPDATE agent_actions SET status='proposed' WHERE id=?", (action["id"],)
        )
    conn.commit()
    assert (
        operation(client, run, action, "prepare_connection_renewal").status_code == 409
    )
    assert (
        conn.execute(
            "SELECT lock_token FROM agent_runs WHERE id=?", (run["id"],)
        ).fetchone()[0]
        == "abandoned"
    )
    assert not conn.execute("SELECT 1 FROM provider_connection_grants").fetchone()
    assert len(calls) == 1


@pytest.mark.parametrize("paused", [False, True])
def test_restart_reconnects_same_run_without_research_replay_or_action_approval(
    between_actions, paused
):
    client, deps, _, run, action, calls, _ = between_actions
    if paused:
        from api.runtime_composition import default_runtime

        default_runtime(deps).pause_run(run_id=run["id"])
    conn = get_connection()
    old_requests = [
        tuple(r)
        for r in conn.execute("SELECT * FROM provider_usage_requests ORDER BY call_id")
    ]
    old_effect = [
        tuple(r) for r in conn.execute("SELECT * FROM approval_effect_executions")
    ]
    declaration = tuple(
        conn.execute("SELECT * FROM provider_budget_declarations").fetchone()
    )
    access_payload, headers = signed({"operation": "access", "run_id": run["id"]})
    state = client.post(
        "/provider-sessions", content=access_payload, headers=headers
    ).json()
    assert state["renewal"]["completed_actions"] == 1
    assert state["renewal"]["recorded_charge"] == "0.002"
    assert state["renewal"]["maximum_replacement_ceiling"] == "4.99"
    review = prepare(between_actions)
    assert review["proposal"]["funding"]["remaining_credits"] == "4.998"
    first = confirm(between_actions, review)
    assert first.status_code == 200, first.text
    assert first.json()["action_approval_granted"] is False
    assert confirm(between_actions, review).json() == first.json()
    assert (
        conn.execute("SELECT count(*) FROM provider_connection_grants").fetchone()[0]
        == 1
    )
    assert deps.agent_runs.get_agent_run(run_id=run["id"])["status"] == (
        "paused" if paused else "running"
    )
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "proposed"
    )
    assert [
        tuple(r)
        for r in conn.execute("SELECT * FROM provider_usage_requests ORDER BY call_id")
    ] == old_requests
    assert [
        tuple(r) for r in conn.execute("SELECT * FROM approval_effect_executions")
    ] == old_effect
    assert (
        tuple(conn.execute("SELECT * FROM provider_budget_declarations").fetchone())
        == declaration
    )
    assert operation(client, run, action).status_code == 409  # No implicit approval.
    assert len(calls) == 2
    if paused:
        return  # Reconnection cannot clear an operator pause.
    approve_first(client, run, action)
    executed = operation(client, run, action)
    assert executed.status_code == 200, executed.text
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "executed"
    )
    assert len(calls) == 3  # One new intent-classification call; no research replay.
    assert "product gap research agent" not in str(calls[2]).lower()
    requests = [
        dict(r)
        for r in conn.execute("SELECT * FROM provider_usage_requests ORDER BY rowid")
    ]
    assert requests[-1]["connection_grant_id"] == first.json()["grant_id"]
    assert (
        requests[-1]["credential_fingerprint"]
        == hashlib.sha256(NEW_KEY.encode()).hexdigest()
    )
    assert (
        deps.provider_usage.get_summary(tenant_id=OWNER[0], workflow_id=run["id"])[
            "observed_charge"
        ]
        == "0.003"
    )
    assert conn.execute("SELECT count(*) FROM experiment_metrics").fetchone()[0] == 1
    assert conn.execute("SELECT count(*) FROM agent_runs").fetchone()[0] == 1
    assert NEW_KEY not in str(
        [tuple(r) for r in conn.execute("SELECT * FROM provider_connection_grants")]
    )


@pytest.mark.parametrize(
    "change",
    [
        "revision",
        "inputs",
        "membership",
        "principal",
        "terminal",
        "lease",
        "model",
        "other_user",
        "live_old_key",
        "digest",
        "proposal_expiry",
        "key_cap",
    ],
)
def test_stale_or_unauthorized_renewal_cannot_grant_access(
    between_actions, monkeypatch, change
):
    client, deps, _, run, action, calls, _ = between_actions
    review = prepare(between_actions)
    conn = get_connection()
    if change == "revision":
        conn.execute(
            "UPDATE agent_runs SET active_graph_revision=active_graph_revision+1"
        )
    elif change == "inputs":
        conn.execute(
            "UPDATE agent_actions SET inputs_json='{}' WHERE id=?", (action["id"],)
        )
    elif change == "membership":
        conn.execute("DELETE FROM client_users")
    elif change == "principal":
        conn.execute("UPDATE principals SET status='inactive' WHERE id=?", (OWNER[1],))
    elif change == "terminal":
        conn.execute("UPDATE agent_runs SET status='canceled'")
    elif change == "lease":
        assert deps.agent_runs.acquire_run_lock(run_id=run["id"], lock_token="other")
    elif change == "model":
        deps.session_providers.select(owner=OWNER, model="provider/second")
    elif change == "key_cap":
        manager = deps.session_providers
        manager._connections[manager.state(owner=OWNER)["connection_id"]].ceiling = "5"
    elif change == "live_old_key":
        monkeypatch.setattr(
            "infrastructure.db.agent.provider_recovery_funding.datetime", datetime
        )
    elif change == "digest":
        review["proposal_digest"] = "0" * 64
    elif change == "proposal_expiry":

        class Expired(datetime):
            @classmethod
            def now(cls, tz=None):
                return Later.now() + timedelta(minutes=11)

        monkeypatch.setattr(
            "infrastructure.db.agent.provider_connection_renewal.datetime", Expired
        )
    conn.commit()
    if change == "other_user":
        payload = {
            "operation": "confirm_connection_renewal",
            "run_id": run["id"],
            "action_id": action["id"],
            "proposal_id": review["proposal"]["proposal_id"],
            "proposal_digest": review["proposal_digest"],
        }
        body, headers = signed(
            payload, owner=(OWNER[0], "human:another-user", "other-login")
        )
        denied = client.post("/provider-sessions", content=body, headers=headers)
    else:
        denied = confirm(between_actions, review)
    assert denied.status_code in {401, 403, 409}, denied.text
    assert not conn.execute("SELECT 1 FROM provider_connection_grants").fetchone()
    assert len(calls) == 2


def test_same_human_can_confirm_exact_reconnection_review_after_signing_in_again(
    between_actions,
):
    client, deps, _, run, action, calls, _ = between_actions
    review = prepare(between_actions)
    body, headers = signed(
        {
            "operation": "confirm_connection_renewal",
            "run_id": run["id"],
            "action_id": action["id"],
            "proposal_id": review["proposal"]["proposal_id"],
            "proposal_digest": review["proposal_digest"],
        },
        owner=(*OWNER[:2], "fresh-login"),
    )
    response = client.post("/provider-sessions", content=body, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["action_approval_granted"] is False
    assert len(calls) == 2
    current = deps.agent_actions.get_agent_action(action_id=action["id"])
    assert current["status"] == "proposed" and current["approval_id"] is None


def test_competing_and_duplicate_confirmations_are_atomic(between_actions):
    first, second = prepare(between_actions), prepare(between_actions)
    with ThreadPoolExecutor(2) as pool:
        responses = list(
            pool.map(lambda review: confirm(between_actions, review), (first, second))
        )
    assert sorted(r.status_code for r in responses) == [200, 409]
    winner = first if responses[0].status_code == 200 else second
    with ThreadPoolExecutor(2) as pool:
        repeats = list(pool.map(lambda _: confirm(between_actions, winner), range(2)))
    assert all(r.status_code == 200 for r in repeats)
    assert repeats[0].json() == repeats[1].json()
    assert (
        get_connection()
        .execute("SELECT count(*) FROM provider_connection_grants")
        .fetchone()[0]
        == 1
    )
    assert len(between_actions[5]) == 2


def test_replacement_cannot_reset_the_original_allowance_even_on_a_fresh_review(
    between_actions,
):
    client, deps, _, run, action, calls, _ = between_actions
    manager = deps.session_providers
    manager._connections[manager.state(owner=OWNER)["connection_id"]].ceiling = "5"
    denied = operation(client, run, action, "prepare_connection_renewal")
    assert denied.status_code == 409 and "4.99" in denied.text
    assert (
        not get_connection()
        .execute("SELECT 1 FROM provider_connection_grants")
        .fetchone()
    )
    assert len(calls) == 2


def test_access_can_be_reviewed_before_the_first_dispatch_without_inventing_charge_evidence(
    session_api, monkeypatch
):
    client, deps, connection, run, _ = _new_session_run(session_api)
    action = deps.agent_actions.list_agent_actions(agent_run_id=run["id"])[0]
    result = (client, deps, None, run, action)
    review = prepare(result)
    assert review["proposal"]["funding"]["recorded_charge"] == "0"
    assert review["proposal"]["funding"]["remaining_credits"] == "5"
    assert confirm(result, review).status_code == 200
    conn = get_connection()
    assert not conn.execute("SELECT 1 FROM provider_usage_requests").fetchone()
    assert not conn.execute("SELECT 1 FROM approval_records").fetchone()
    assert all(
        a["status"] == "proposed"
        for a in deps.agent_actions.list_agent_actions(agent_run_id=run["id"])
    )

    # A later checkpoint still needs its own exact action reauthorization;
    # access renewal must neither substitute for it nor break its old codec.
    calls = []

    def post(url, **kwargs):
        calls.append(kwargs["json"])
        if len(calls) > 1:
            connection[2][0] += Decimal("0.001")
        data = paid(charge="0.001", identity=f"gen-renewal-checkpoint-{len(calls)}")
        data["choices"][0]["message"]["content"] = (
            '{"products":[{"name":"Shoe","source_url":"https://example.com/shoe","summary":"Training shoe"}]}'
            if len(calls) == 1
            else "0.8"
        )
        return SimpleNamespace(status_code=200, json=lambda **_: data)

    monkeypatch.setattr("shared.llm.clients.openrouter.requests.post", post)
    monkeypatch.setattr("shared.llm.openrouter_accounting.COUNTER_RECHECK_DELAYS", ())
    approve_first(client, run, action)
    assert operation(client, run, action).json()["status"] == "paused"
    state = operation(client, run, action, "checkpoint").json()
    assert state["available"] and state["saved_responses"] == 1
    original = dict(conn.execute("SELECT * FROM provider_usage_requests").fetchone())
    connection[2][0] = Decimal("0.001")
    monkeypatch.setattr(
        "application.services.agent_runtime.approval_authorization._utcnow", Later.now
    )
    monkeypatch.setattr("infrastructure.db.agent.checkpoint_scope.datetime", Later)
    monkeypatch.setattr(
        "infrastructure.db.agent.provider_reauthorization.datetime", Later
    )
    assert (
        operation(
            client,
            run,
            action,
            "continue",
            checkpoint_digest=state["checkpoint_digest"],
        ).status_code
        == 409
    )
    checkpoint_review = operation(client, run, action, "prepare_reauthorization")
    assert checkpoint_review.status_code == 200, checkpoint_review.text
    checkpoint_review = checkpoint_review.json()
    confirmed = operation(
        client,
        run,
        action,
        "confirm_reauthorization",
        proposal_id=checkpoint_review["proposal"]["proposal_id"],
        proposal_digest=checkpoint_review["proposal_digest"],
    )
    assert confirmed.status_code == 200, confirmed.text
    continued = operation(
        client, run, action, "continue", checkpoint_digest=state["checkpoint_digest"]
    )
    assert continued.status_code == 200, continued.text
    assert len(calls) == 2
    assert (
        deps.agent_actions.get_agent_action(action_id=action["id"])["status"]
        == "executed"
    )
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
        conn.execute("SELECT count(*) FROM provider_access_grants").fetchone()[0] == 2
    )


def test_grant_and_audit_commit_together_and_expired_grants_do_not_fall_back(
    between_actions, monkeypatch
):
    run = between_actions[3]
    assert between_actions[1].agent_runs.acquire_run_lock(
        run_id=run["id"], lock_token="expired-before-audit"
    )
    expire_run_lease(run)
    review = prepare(between_actions)
    conn = get_connection()
    conn.execute(
        "CREATE TRIGGER reject_renewal_event BEFORE INSERT ON agent_events WHEN NEW.event_type='provider_connection_renewed' BEGIN SELECT RAISE(ABORT,'injected renewal audit failure'); END"
    )
    conn.commit()
    with pytest.raises(sqlite3.IntegrityError, match="injected renewal audit failure"):
        confirm(between_actions, review)
    assert not conn.execute("SELECT 1 FROM provider_connection_grants").fetchone()
    assert (
        conn.execute(
            "SELECT lock_token FROM agent_runs WHERE id=?", (run["id"],)
        ).fetchone()[0]
        == "expired-before-audit"
    )
    conn.execute("DROP TRIGGER reject_renewal_event")
    conn.commit()
    assert confirm(between_actions, review).status_code == 200
    assert (
        conn.execute(
            "SELECT lock_token FROM agent_runs WHERE id=?", (run["id"],)
        ).fetchone()[0]
        is None
    )

    class Expired(datetime):
        @classmethod
        def now(cls, tz=None):
            return Later.now() + timedelta(hours=2)

    monkeypatch.setattr(
        "infrastructure.db.agent.provider_recovery_grants.datetime", Expired
    )
    client, deps, _, run, action, calls, _ = between_actions
    assert operation(client, run, action).status_code == 409
    assert len(calls) == 2
    with pytest.raises(ValueError, match="expired"):
        deps.provider_usage.get_budget_policy(
            tenant_id=OWNER[0],
            workflow_id=run["id"],
            credential_fingerprint=hashlib.sha256(KEY.encode()).hexdigest(),
        )


def test_an_old_sql_request_writer_cannot_spend_a_renewed_key(
    between_actions, monkeypatch
):
    import infrastructure.db.agent.provider_budget as provider_budget

    client, deps, _, run, action, calls, _ = between_actions
    assert confirm(between_actions, prepare(between_actions)).status_code == 200
    approve_first(client, run, action)

    def legacy(**request):
        conn = get_connection()
        try:
            check = provider_budget.prepare_request(
                conn,
                **{
                    k: request[k]
                    for k in (
                        "tenant_id",
                        "workflow_id",
                        "call_id",
                        "credential_fingerprint",
                    )
                },
                snapshot=request["budget_snapshot"],
            )
            # This writer knows the budget observation but predates the new
            # connection grant column. It must fail before HTTP transport.
            conn.execute(
                "INSERT INTO provider_usage_requests (call_id,tenant_id,workflow_id,action_id,execution_id,requested_model,request_hash,lease_token_hash,started_at,credential_fingerprint,budget_observation_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                tuple(
                    request[k]
                    for k in (
                        "call_id",
                        "tenant_id",
                        "workflow_id",
                        "action_id",
                        "execution_id",
                        "requested_model",
                        "request_hash",
                    )
                )
                + (
                    hashlib.sha256(request["lock_token"].encode()).hexdigest(),
                    datetime.now(timezone.utc).isoformat(),
                    request["credential_fingerprint"],
                    check,
                ),
            )
            conn.commit()
        finally:
            conn.rollback()

    monkeypatch.setattr(deps.provider_usage, "start_request", legacy)
    response = operation(client, run, action)
    # The classifier may use its local fallback, but it cannot dispatch a model.
    assert response.status_code in {200, 409}, response.text
    assert len(calls) == 2
    assert (
        get_connection()
        .execute("SELECT count(*) FROM provider_usage_requests")
        .fetchone()[0]
        == 2
    )

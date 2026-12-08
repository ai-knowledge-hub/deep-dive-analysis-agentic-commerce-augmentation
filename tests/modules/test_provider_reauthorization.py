"""Recovery crosses expired authority and lost credentials without rebilling a prefix."""

from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import hashlib
import json
from urllib.parse import parse_qs, urlparse

import pytest

from infrastructure.db.core.connection import get_connection
from infrastructure.llm import session_connections as memory
from tests.modules.test_provider_checkpoint_recovery import (
    pending as checkpoint_pending,
    operation,
)
from tests.modules.test_operator_workspace import workspace_api as workspace_api
from tests.modules.test_session_provider_connections import (
    KEY,
    OWNER,
    session_api as session_api,
    store as store,
)
from tests.modules.test_provider_budget_evidence import snapshot

NEW_KEY = "sk-or-v1-" + "b" * 64
NEW_FP = hashlib.sha256(NEW_KEY.encode()).hexdigest()


class Later(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime.now(timezone.utc) + timedelta(hours=2)


@pytest.fixture
def recoverable(session_api, monkeypatch, request):
    connection = session_api[2]
    expiries = {
        False: (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        True: (datetime.now(timezone.utc) + timedelta(hours=4)).isoformat(),
    }

    def metadata(key):
        fresh = key == NEW_KEY
        cap = Decimal("4.99") if fresh else Decimal("5")
        return snapshot(
            usage=str(connection[2][0]),
            limit=str(cap),
            limit_remaining=str(cap - connection[2][0]),
            credential_fingerprint=NEW_FP
            if fresh
            else hashlib.sha256(KEY.encode()).hexdigest(),
            include_byok_in_limit=False,
            expires_at=expiries[fresh],
        )

    for path in (
        "infrastructure.llm.session_connections.read_key_budget",
        "infrastructure.llm.provider_accounting.read_key_budget",
        "shared.llm.clients.openrouter.read_key_budget",
    ):
        monkeypatch.setattr(path, metadata)
    result = checkpoint_pending.__wrapped__(session_api, monkeypatch, request)
    client, deps, connection, run, action, calls, state = result
    connection[0].disconnect(owner=OWNER)
    connection[2][0] = Decimal("0")
    monkeypatch.setattr(memory, "exchange_code", lambda *args: NEW_KEY)
    started = connection[0].begin(
        owner=OWNER, callback="http://localhost/callback", ceiling="4.99"
    )
    oauth_state = parse_qs(urlparse(started["authorization_url"]).query)["state"][0]
    connection[0].complete(owner=OWNER, state=oauth_state, code="fresh-code")
    connection[0].select(owner=OWNER, model="provider/first")
    # Advance the authority clocks beyond both the old key and action expiry.
    # SQLite leases and short-lived BFF assertions retain their real clock.
    for path in (
        "infrastructure.db.agent.provider_reauthorization.datetime",
        "infrastructure.db.agent.provider_recovery_funding.datetime",
        "infrastructure.db.agent.checkpoint_scope.datetime",
    ):
        monkeypatch.setattr(path, Later)
    monkeypatch.setattr(
        "application.services.agent_runtime.approval_authorization._utcnow", Later.now
    )
    return result


def prepare(result):
    client, _, _, run, action, _, _ = result
    response = operation(client, run, action, "prepare_reauthorization")
    assert response.status_code == 200, response.text
    return response.json()


def confirm(result, review):
    client, _, _, run, action, _, _ = result
    return operation(
        client,
        run,
        action,
        "confirm_reauthorization",
        proposal_id=review["proposal"]["proposal_id"],
        proposal_digest=review["proposal_digest"],
    )


def test_fresh_human_grant_continues_same_effect_and_replays_no_paid_prefix(
    recoverable,
):
    client, deps, connection, run, action, calls, state = recoverable
    conn = get_connection()
    original = dict(conn.execute("SELECT * FROM provider_usage_requests").fetchone())
    declaration = dict(
        conn.execute("SELECT * FROM provider_budget_declarations").fetchone()
    )
    creation = json.dumps(run["objective"], sort_keys=True)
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
    review = prepare(recoverable)
    assert review["proposal"]["funding"]["remaining_credits"] == "4.999"
    assert len(calls) == 1
    assert confirm(recoverable, review).status_code == 200
    assert (
        confirm(recoverable, review).status_code == 200
    )  # Lost confirmation response is replayable.
    assert (
        conn.execute("SELECT count(*) FROM provider_recovery_grants").fetchone()[0] == 1
    )
    assert len(calls) == 1  # Confirmation authorizes; it does not execute.
    response = operation(
        client, run, action, "continue", checkpoint_digest=state["checkpoint_digest"]
    )
    assert response.status_code == 200, response.text
    assert len(calls) == 2 and calls[0] != calls[1]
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
        dict(conn.execute("SELECT * FROM provider_budget_declarations").fetchone())
        == declaration
    )
    assert (
        json.dumps(
            deps.agent_runs.get_agent_run(run_id=run["id"])["objective"], sort_keys=True
        )
        == creation
    )
    assert (
        conn.execute("SELECT count(*) FROM approval_effect_executions").fetchone()[0]
        == 1
    )
    assert (
        conn.execute("SELECT status FROM approval_effect_executions").fetchone()[0]
        == "succeeded"
    )
    assert (
        conn.execute("SELECT count(*) FROM experiment_retrieval_snapshots").fetchone()[
            0
        ]
        == 1
    )
    usage = deps.provider_usage.get_summary(
        tenant_id=run["client_id"], workflow_id=run["id"]
    )
    assert usage["observed_charge"] == "0.002" and usage["total_request_count"] == 2
    assert (
        len(
            {
                row[0]
                for row in conn.execute(
                    "SELECT credential_fingerprint FROM provider_usage_requests"
                )
            }
        )
        == 2
    )
    assert confirm(recoverable, review).status_code == 409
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
    assert len(calls) == 2
    for table in ("provider_recovery_proposals", "provider_recovery_grants"):
        assert NEW_KEY not in str(
            [tuple(r) for r in conn.execute(f"SELECT * FROM {table}")]
        )


@pytest.mark.parametrize(
    "change",
    [
        "digest",
        "model",
        "membership",
        "source",
        "revision",
        "key_cap",
        "live_old_key",
        "approval_revoked",
        "response_corrupt",
        "competing_lease",
        "unrelated_stop",
    ],
)
def test_changed_recovery_cannot_install_authority_or_dispatch(
    recoverable, monkeypatch, change
):
    client, deps, connection, run, action, calls, state = recoverable
    review = prepare(recoverable)
    conn = get_connection()
    if change == "digest":
        review["proposal_digest"] = "0" * 64
    elif change == "model":
        connection[0].select(owner=OWNER, model="provider/second")
    elif change == "membership":
        conn.execute("DELETE FROM client_users")
    elif change == "source":
        conn.execute("UPDATE query_battery_queries SET query_text='Different buyer'")
    elif change == "revision":
        conn.execute(
            "UPDATE agent_runs SET active_graph_revision=active_graph_revision+1"
        )
    elif change == "key_cap":
        current = connection[0]._connections[
            connection[0].state(owner=OWNER)["connection_id"]
        ]
        current.ceiling = "5"
    elif change == "live_old_key":
        monkeypatch.setattr(
            "infrastructure.db.agent.provider_recovery_funding.datetime", datetime
        )
    elif change == "approval_revoked":
        conn.execute(
            "DROP TRIGGER IF EXISTS approval_records_history_matches_projection"
        )
        conn.execute("UPDATE approval_records SET current_status='revoked'")
    elif change == "response_corrupt":
        conn.execute("DROP TRIGGER provider_response_checkpoints_no_update")
        conn.execute("UPDATE provider_response_checkpoints SET content='changed'")
    elif change == "competing_lease":
        assert deps.agent_runs.acquire_run_lock(
            run_id=run["id"], lock_token="competing"
        )
    elif change == "unrelated_stop":
        conn.execute(
            "UPDATE agent_runs SET error_text='Operator pause requiring its own resume decision'"
        )
    conn.commit()
    denied = confirm(recoverable, review)
    assert denied.status_code in (403, 409), denied.text
    assert not conn.execute("SELECT 1 FROM provider_recovery_grants").fetchone()
    assert len(calls) == 1


def test_concurrent_distinct_decisions_have_one_grant_and_keep_execution_separate(
    recoverable,
):
    first, second = prepare(recoverable), prepare(recoverable)
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda p: confirm(recoverable, p), (first, second)))
    assert sorted(r.status_code for r in responses) == [200, 409]
    conn = get_connection()
    assert (
        conn.execute("SELECT count(*) FROM provider_recovery_grants").fetchone()[0] == 1
    )
    assert len(recoverable[5]) == 1
    assert conn.execute("SELECT status FROM agent_runs").fetchone()[0] == "paused"


@pytest.mark.parametrize(
    "boundary", ["proposal", "grant", "revocation", "source", "key_scope", "old_writer"]
)
def test_recovery_authority_is_checked_at_each_later_boundary(
    recoverable, monkeypatch, boundary
):
    client, deps, connection, run, action, calls, state = recoverable
    review = prepare(recoverable)
    if boundary == "proposal":

        class MuchLater(datetime):
            @classmethod
            def now(cls, tz=None):
                return Later.now() + timedelta(minutes=11)

        monkeypatch.setattr(
            "infrastructure.db.agent.provider_reauthorization.datetime", MuchLater
        )
        assert confirm(recoverable, review).status_code == 409
    else:
        assert confirm(recoverable, review).status_code == 200
        conn = get_connection()
        if boundary == "grant":
            monkeypatch.setattr(
                "infrastructure.db.agent.provider_recovery_grants.datetime",
                type(
                    "Expired",
                    (datetime,),
                    {
                        "now": classmethod(
                            lambda cls, tz=None: Later.now() + timedelta(hours=2)
                        )
                    },
                ),
            )
        elif boundary == "revocation":
            conn.execute("UPDATE approval_records SET current_status='revoked'")
        elif boundary == "source":
            conn.execute(
                "UPDATE query_battery_queries SET query_text='Late source change'"
            )
        elif boundary == "key_scope":
            with pytest.raises(ValueError, match="reserved"):
                deps.provider_usage.require_unenrolled_key(
                    credential_fingerprint=NEW_FP
                )
            # An ordinary writer cannot dispatch with the superseded key.
            import infrastructure.db.agent.provider_budget as budget

            with pytest.raises(ValueError, match="does not match"):
                budget.get_policy(
                    tenant_id=run["client_id"],
                    workflow_id=run["id"],
                    credential_fingerprint=hashlib.sha256(KEY.encode()).hexdigest(),
                )
            return
        elif boundary == "old_writer":
            with pytest.raises(ValueError, match="single key counter"):
                from infrastructure.db.agent.provider_budget import seal_budget

                seal_budget(
                    tenant_id=run["client_id"], workflow_id=run["id"], snapshot={}
                )
            return
        conn.commit()
        denied = operation(
            client,
            run,
            action,
            "continue",
            checkpoint_digest=state["checkpoint_digest"],
        )
        assert denied.status_code == 409, denied.text
    assert len(calls) == 1


def test_expired_action_can_be_reauthorized_without_replacing_a_live_key(
    checkpoint_pending, monkeypatch
):
    client, deps, connection, run, action, calls, state = checkpoint_pending
    connection[2][0] = Decimal("0.001")
    for path in (
        "infrastructure.db.agent.provider_reauthorization.datetime",
        "infrastructure.db.agent.provider_recovery_funding.datetime",
        "infrastructure.db.agent.checkpoint_scope.datetime",
    ):
        monkeypatch.setattr(path, Later)
    monkeypatch.setattr(
        "application.services.agent_runtime.approval_authorization._utcnow", Later.now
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
    review = prepare(checkpoint_pending)
    assert review["proposal"]["funding"]["replaces_key"] is False
    assert review["proposal"]["binding"]["ceiling"] == "5"
    assert confirm(checkpoint_pending, review).status_code == 200
    response = operation(
        client, run, action, "continue", checkpoint_digest=state["checkpoint_digest"]
    )
    assert response.status_code == 200, response.text
    assert len(calls) == 2


def test_replacement_connection_cannot_receive_a_reset_five_credit_allowance(
    recoverable, monkeypatch
):
    client, deps, connection, run, action, calls, _ = recoverable
    live = connection[0]._connections[connection[0].state(owner=OWNER)["connection_id"]]
    live.ceiling = "5"
    read = deps.provider_accounting.read_budget_evidence
    monkeypatch.setattr(
        deps.provider_accounting,
        "read_budget_evidence",
        lambda **kw: {**read(**kw), "limit": "5", "limit_remaining": "5"},
    )
    denied = operation(client, run, action, "prepare_reauthorization")
    assert denied.status_code == 409 and "4.99" in denied.text
    assert len(calls) == 1
    assert (
        not get_connection()
        .execute("SELECT 1 FROM provider_recovery_proposals")
        .fetchone()
    )

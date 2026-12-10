"""Private OpenRouter session connections, without secret persistence."""

import json
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from api.composition import default_deps
from api.runtime_composition import default_runtime, default_completion_coordinator
from api.utils.provider_session_auth import provider_owner
from application.services.provider_connections import (
    run_provider_binding,
    ensure_provider_enrolled,
    require_run_provider,
)
from application.services.agent_runtime.runtime import AgentRuntimeError
from application.services.agent_runtime.capabilities import CapabilityExecutionError
from application.services.agent_runtime.runtime.provider_reauthorization import (
    review_reauthorization,
)
from application.services.agent_runtime.runtime.provider_renewal import (
    review_connection_renewal,
)
from shared.config.env import get_settings
from application.services.agent_runtime.approval_renewal import review_approval_renewal


router = APIRouter(prefix="/provider-sessions", tags=["provider-sessions"])
OPERATIONS = {
    "approval_renewal_state": {"run_id", "action_id"},
    "prepare_approval_renewal": {"run_id", "action_id"},
    "confirm_approval_renewal": {
        "run_id",
        "action_id",
        "proposal_id",
        "proposal_digest",
    },
    "state": set(),
    "begin": {"ceiling"},
    "complete": {"state", "code"},
    "select": {"model"},
    "heartbeat": set(),
    "disconnect": set(),
    "step": {"run_id", "action_id"},
    "enroll": {"run_id"},
    "forget": {"connection_id", "token"},
    "checkpoint": {"run_id", "action_id"},
    "continue": {"run_id", "action_id", "checkpoint_digest"},
    "prepare_reauthorization": {"run_id", "action_id"},
    "confirm_reauthorization": {
        "run_id",
        "action_id",
        "proposal_id",
        "proposal_digest",
    },
    "access": {"run_id"},
    "prepare_connection_renewal": {"run_id", "action_id"},
    "confirm_connection_renewal": {
        "run_id",
        "action_id",
        "proposal_id",
        "proposal_digest",
    },
}


def _operate(payload, owner, deps):
    store, operation = deps.session_providers, payload["operation"]
    if operation == "begin":
        return store.begin(
            owner=owner,
            callback=get_settings().frontend_url.rstrip("/")
            + "/api/ai-providers/callback/"
            + quote(owner[0], safe=""),
            ceiling=payload["ceiling"],
            retention=payload.get("retention", "page_session"),
        )
    if operation == "complete":
        return store.complete(owner=owner, state=payload["state"], code=payload["code"])
    if operation == "select":
        return store.select(owner=owner, model=payload["model"])
    if operation in {
        "approval_renewal_state",
        "prepare_approval_renewal",
        "confirm_approval_renewal",
        "step",
        "enroll",
        "checkpoint",
        "continue",
        "prepare_reauthorization",
        "confirm_reauthorization",
        "access",
        "prepare_connection_renewal",
        "confirm_connection_renewal",
    }:
        run = deps.agent_runs.get_agent_run(
            run_id=payload["run_id"], client_id=owner[0]
        )
        if not run or run["principal_id"] != owner[1]:
            raise LookupError("Run unavailable")
        if operation in {
            "approval_renewal_state",
            "prepare_approval_renewal",
            "confirm_approval_renewal",
        }:
            return review_approval_renewal(
                deps=deps,
                run=run,
                owner=owner,
                payload=payload,
                completion_reader=default_completion_coordinator(
                    deps
                ).get_completion_read_model,
            )
        if operation in {"prepare_reauthorization", "confirm_reauthorization"}:
            return review_reauthorization(
                deps=deps, run=run, owner=owner, payload=payload
            )
        if operation in {"prepare_connection_renewal", "confirm_connection_renewal"}:
            return review_connection_renewal(
                deps=deps,
                run=run,
                owner=owner,
                payload=payload,
                completion_reader=default_completion_coordinator(
                    deps
                ).get_completion_read_model,
            )
        binding = run_provider_binding(
            deps,
            run,
            original=operation == "checkpoint",
            allow_expired=operation == "access",
        )
        if binding is None:
            raise ValueError(
                "Only session-connected runs can use this execution control"
            )
        if operation == "access":
            from datetime import datetime, timezone

            grant = deps.provider_usage.get_recovery_grant(
                tenant_id=owner[0], workflow_id=run["id"], active=False
            )
            return {
                "binding": binding,
                "authorization_valid": not grant
                or datetime.fromisoformat(grant["expires_at"])
                > datetime.now(timezone.utc),
                "renewal": deps.provider_usage.connection_renewal_state(
                    tenant_id=owner[0], workflow_id=run["id"], principal_id=owner[1]
                ),
            }
        if operation == "checkpoint":
            # Private response text never crosses this read projection.
            return deps.provider_usage.checkpoint_state(
                tenant_id=owner[0],
                workflow_id=run["id"],
                action_id=payload["action_id"],
                review_only=True,
            )
        current = store.state(owner=owner)
        if current.get("connection_id") != binding["connection_id"]:
            raise ValueError("This sign-in session does not own the run's connection")
        if operation == "enroll":
            ensure_provider_enrolled(deps, run)
            return {"run_id": run["id"], "budget_enrolled": True}
        require_run_provider(deps, run)
        result = default_runtime(deps).step_once(
            run_id=run["id"],
            user_id=owner[1].removeprefix("human:"),
            expected_action_id=payload["action_id"],
            checkpoint_digest=payload.get("checkpoint_digest"),
            provider_owner=owner,
        )
        return {
            "run_id": run["id"],
            "action_id": (result.action or {}).get("id"),
            "status": result.run.get("status"),
            "message": result.message,
        }
    return getattr(store, operation)(owner=owner)


@router.post("")
async def provider_session(request: Request, deps=Depends(default_deps)):
    raw = bytearray()
    try:
        async for chunk in request.stream():
            raw.extend(chunk)
            if len(raw) > 8192:
                raise ValueError()
        payload = json.loads(raw)
        if type(payload) is not dict:
            raise ValueError()
        operation = payload.get("operation")
        if (
            type(operation) is not str
            or operation not in OPERATIONS
            or not OPERATIONS[operation] | {"operation"} <= set(payload)
            or set(payload)
            - (
                OPERATIONS[operation]
                | {"operation"}
                | ({"retention"} if operation == "begin" else set())
            )
        ):
            raise ValueError()
        if any(type(v) is not str or not 1 <= len(v) <= 2048 for v in payload.values()):
            raise ValueError()
    except Exception:
        raise HTTPException(400, "Invalid provider session request") from None
    if operation == "forget":
        return JSONResponse(
            deps.session_providers.forget(
                identity=payload["connection_id"], token=payload["token"]
            ),
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )
    owner = provider_owner(request, operation=operation, body=raw)
    try:
        result = await run_in_threadpool(_operate, payload, owner, deps)
        return JSONResponse(
            result,
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )
    except LookupError:
        raise HTTPException(404, "Provider connection or run unavailable") from None
    except (ValueError, AgentRuntimeError, CapabilityExecutionError) as error:
        raise HTTPException(409, str(error)) from None

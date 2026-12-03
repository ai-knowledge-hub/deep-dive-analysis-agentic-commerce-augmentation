"""Capture assessments under human authority, separate from agent execution."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from api.composition import default_deps
from api.utils.diagnostic_auth import diagnostic_actor
from api.utils.tenancy import has_client_role
from application.services.diagnostics.service import DiagnosticService
from domain.diagnostics.models import (
    DiagnosticConflict,
    ObservationInput,
    ProtocolDefinition,
)

router = APIRouter(prefix="/diagnostics", tags=["diagnostics"])


class DiagnosticRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: str = Field(min_length=1, max_length=160)
    experiment_id: str = Field(min_length=1, max_length=160)
    operation: Literal["read", "freeze", "observe"]
    protocol_id: str | None = Field(default=None, min_length=1, max_length=160)
    definition: ProtocolDefinition | None = None
    observation: ObservationInput | None = None

    @model_validator(mode="after")
    def payload(self):
        if (
            (self.definition is not None) != (self.operation == "freeze")
            or (self.observation is not None) != (self.operation == "observe")
            or (self.operation == "observe" and self.protocol_id is None)
            or (self.operation == "freeze" and self.protocol_id is not None)
        ):
            raise ValueError("Diagnostic payload must match its exact operation")
        return self


@router.post("")
async def diagnostic(request: Request, deps=Depends(default_deps)):
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 131072:
            raise HTTPException(413, "Diagnostic request exceeds 128 KiB")
    try:
        payload = DiagnosticRequest.model_validate_json(bytes(raw))
    except ValidationError as exc:
        raise HTTPException(
            422,
            "Invalid diagnostic capture: "
            + "; ".join(e["msg"] for e in exc.errors(include_input=False)),
        ) from exc

    def authorize():
        return diagnostic_actor(
            request,
            client_id=payload.client_id,
            operation=payload.operation,
            body=bytes(raw),
        )

    actor = authorize()
    service = DiagnosticService(deps=deps)
    scope = {
        "client_id": payload.client_id,
        "experiment_id": payload.experiment_id,
        "authorize": authorize,
    }
    try:
        if payload.operation == "freeze":
            return {
                "protocol": service.freeze(
                    definition=payload.definition, actor_id=actor, **scope
                )
            }
        if payload.operation == "observe":
            return {
                "observation": service.observe(
                    observation=payload.observation,
                    protocol_id=payload.protocol_id,
                    actor_id=actor,
                    **scope,
                )
            }
        return {
            **service.report(protocol_id=payload.protocol_id, **scope),
            "can_record": has_client_role(
                client_id=payload.client_id,
                user_id=actor.removeprefix("human:"),
                allowed_roles={"owner", "admin", "operator"},
            ),
        }
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except DiagnosticConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

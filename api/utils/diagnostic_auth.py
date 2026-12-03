"""Human capture authority; read assertions cannot create diagnostic records."""

import base64
import hashlib
import hmac
import json
import time

from fastapi import HTTPException
from api.utils.principals import (
    _assert_principal_is_active,
    _verify_agent_principal_token,
)
from api.utils.tenancy import require_client_role
from shared.config.env import get_settings


def diagnostic_actor(request, *, client_id, operation, body):
    write = operation in {"freeze", "observe"}
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        claims = _verify_agent_principal_token(authorization.split(" ", 1)[1])
        if (
            claims.get("principal_type") != "human"
            or claims.get("client_id") != client_id
        ):
            raise HTTPException(403, "A human in the requested tenant is required")
        needed = "agent_runs:write" if write else "agent_runs:read"
        if not ({needed, "*"} & set(claims.get("scopes") or [])):
            raise HTTPException(403, "Required diagnostic access scope is missing")
        actor = claims["principal_id"]
    else:
        settings = get_settings()
        secret = (
            settings.operator_command_bff_signing_secret
            if write
            else settings.operator_bff_signing_secret
        )
        if (
            not secret
            or len(secret) < 32
            or (write and secret == settings.operator_bff_signing_secret)
        ):
            raise HTTPException(503, "Diagnostic authentication unavailable")
        try:
            token = request.headers.get("x-diagnostic-assertion", "")
            if len(token) > 4096:
                raise ValueError("length")
            encoded, signature = token.rsplit(".", 1)
            expected = hmac.new(
                secret.encode(), encoded.encode("ascii"), hashlib.sha256
            ).hexdigest()
            claims = json.loads(
                base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
            )
            now = int(time.time())
            if (
                not hmac.compare_digest(expected, signature)
                or set(claims)
                != {"aud", "sub", "tenant", "op", "body_hash", "iat", "exp"}
                or claims["aud"] != "merchant-diagnostic-api.v1"
                or claims["tenant"] != client_id
                or claims["op"] != operation
                or claims["body_hash"] != hashlib.sha256(body).hexdigest()
                or type(claims["iat"]) is not int
                or type(claims["exp"]) is not int
                or not now - 60 <= claims["iat"] <= now + 5
                or not claims["iat"] < claims["exp"] <= claims["iat"] + 60
                or claims["exp"] <= now
                or type(claims["sub"]) is not str
                or not 1 <= len(claims["sub"].strip()) <= 256
            ):
                raise ValueError("claims")
            actor = "human:" + claims["sub"]
        except Exception as exc:
            raise HTTPException(401, "Invalid diagnostic assertion") from exc
    if (
        type(actor) is not str
        or not 1 <= len(actor) <= 262
        or not actor.startswith("human:")
        or not actor.removeprefix("human:").strip()
    ):
        raise HTTPException(403, "A human principal is required")
    _assert_principal_is_active(
        principal_id=actor, principal_type="human", tenant_id=client_id
    )
    require_client_role(
        client_id=client_id,
        user_id=actor.removeprefix("human:"),
        allowed_roles={"owner", "admin", "operator"}
        if write
        else {"owner", "admin", "operator", "analyst"},
    )
    return actor

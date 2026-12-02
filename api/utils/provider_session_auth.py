"""Separate BFF audience for private, sign-in-bound provider connections."""

import base64
import hashlib
import hmac
import json
import time

from fastapi import HTTPException

from api.utils.principals import _assert_principal_is_active
from api.utils.tenancy import require_client_role
from shared.config.env import get_settings


def provider_owner(request, *, operation, body):
    settings = get_settings()
    secret = settings.operator_command_bff_signing_secret
    if not secret or len(secret) < 32 or secret == settings.operator_bff_signing_secret:
        raise HTTPException(503, "Provider session authentication is unavailable")
    try:
        token = request.headers.get("x-provider-session-assertion") or ""
        if len(token) > 4096:
            raise ValueError()
        encoded, signature = token.rsplit(".", 1)
        if not hmac.compare_digest(
            hmac.new(
                secret.encode(), encoded.encode("ascii"), hashlib.sha256
            ).hexdigest(),
            signature,
        ):
            raise ValueError()
        claims = json.loads(
            base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        )
        if set(claims) != {
            "aud",
            "sub",
            "tenant",
            "sid",
            "op",
            "body_hash",
            "iat",
            "exp",
            "nonce",
        }:
            raise ValueError()
        if (
            claims["aud"] != "provider-session.v1"
            or claims["op"] != operation
            or claims["body_hash"] != hashlib.sha256(body).hexdigest()
        ):
            raise ValueError()
        if any(
            type(claims[f]) is not str or not 1 <= len(claims[f]) <= 256
            for f in ("sub", "tenant", "sid", "nonce")
        ):
            raise ValueError()
        now = int(time.time())
        if (
            type(claims["iat"]) is not int
            or type(claims["exp"]) is not int
            or not now - 30 <= claims["iat"] <= now + 5
            or not now < claims["exp"] <= claims["iat"] + 30
        ):
            raise ValueError()
    except Exception:
        raise HTTPException(401, "Invalid provider session assertion") from None
    require_client_role(
        client_id=claims["tenant"],
        user_id=claims["sub"],
        allowed_roles={"owner", "admin", "operator"},
    )
    principal = "human:" + claims["sub"]
    _assert_principal_is_active(
        principal_id=principal, principal_type="human", tenant_id=claims["tenant"]
    )
    return claims["tenant"], principal, claims["sid"]

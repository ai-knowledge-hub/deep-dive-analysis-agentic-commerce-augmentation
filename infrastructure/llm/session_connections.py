"""Single-process demo connections. Raw credentials and PKCE verifiers live in RAM."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
import base64
import hashlib
import secrets
from threading import RLock, Timer
import time
from urllib.parse import urlencode, urlparse, parse_qs

from domain.workflow.provider_budget import credit_ceiling, require_key
from shared.llm.openrouter_budget import read_key_budget
from shared.llm.openrouter_session import exchange_code, read_models


class ConnectionUnavailable(ValueError):
    pass


def _same_owner(saved, owner, retention):
    # Only completed, explicitly retained access survives a login change. OAuth
    # callbacks still require their exact initiating login and one-time state.
    return saved == owner or (
        retention == "until_expiry"
        and isinstance(owner, (tuple, list))
        and len(owner) == 3
        and all(isinstance(part, str) and part for part in owner)
        and saved[:2] == tuple(owner[:2])
    )


@dataclass(repr=False)
class Connection:
    identity: str
    owner: tuple
    key: str = field(repr=False)
    metadata: dict
    models: list
    ceiling: str
    expires: float
    lease: float
    model: str | None = None
    retention: str = "page_session"
    disconnect_token: str = field(
        default_factory=lambda: secrets.token_urlsafe(32), repr=False
    )


class SessionConnections:
    IDLE_SECONDS = 120
    MAX_SECONDS = 3600
    CAPACITY = 100

    def __init__(self, *, clock=time.time, schedule=True):
        self._clock = clock
        self._lock = RLock()
        self._pending = {}
        self._connections = {}
        if schedule:
            self._schedule()

    def _schedule(self):
        timer = Timer(30, self._sweep)
        timer.daemon = True
        timer.start()

    def _sweep(self):
        with self._lock:
            self._purge()
        self._schedule()

    def _purge(self):
        now = self._clock()
        for identity, connection in list(self._connections.items()):
            if connection.expires <= now or (
                connection.retention == "page_session" and connection.lease <= now
            ):
                connection.key = ""
                del self._connections[identity]
        self._pending = {k: v for k, v in self._pending.items() if v["expires"] > now}

    def begin(self, *, owner, callback, ceiling, retention="page_session"):
        if type(retention) is not str or retention not in {
            "page_session",
            "until_expiry",
        }:
            raise ValueError("Unsupported demo connection retention")
        parsed = urlparse(callback)
        if (
            (
                parsed.scheme != "https"
                and not (
                    parsed.scheme == "http"
                    and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
                )
            )
            or parsed.username
            or parsed.password
            or (parsed.query and parse_qs(parsed.query) != {"tenant": [owner[0]]})
            or parsed.fragment
        ):
            raise ValueError("A secure application callback is required")
        ceiling = credit_ceiling(ceiling)
        if Decimal(ceiling) > 100 or Decimal(ceiling).as_tuple().exponent < -2:
            raise ValueError(
                "Choose a credit limit between 0.01 and 100, with at most two decimals"
            )
        with self._lock:
            self._purge()
            if any(
                c.owner[:2] == owner[:2]
                and (c.retention == "until_expiry" or retention == "until_expiry")
                for c in self._connections.values()
            ):
                raise ValueError(
                    "Restore the existing demo connection or explicitly disconnect it first"
                )
            self._pending = {
                k: v
                for k, v in self._pending.items()
                if not (
                    v["owner"] == owner
                    or (
                        v["owner"][:2] == owner[:2]
                        and (
                            v["retention"] == "until_expiry"
                            or retention == "until_expiry"
                        )
                    )
                )
            }
            if len(self._pending) + len(self._connections) >= self.CAPACITY:
                raise ValueError(
                    "Provider connections are at capacity; try again later"
                )
            nonce, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            self._pending[nonce] = {
                "owner": owner,
                "verifier": verifier,
                "ceiling": ceiling,
                "retention": retention,
                "expires": self._clock() + 600,
            }
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        return {
            "authorization_url": "https://openrouter.ai/auth?"
            + urlencode(
                {
                    "callback_url": callback,
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                    "state": nonce,
                    "limit": ceiling,
                    "expiration": "1-hour",
                    "key_label": "Commerce demo session",
                }
            )
        }

    def complete(self, *, owner, state, code):
        with self._lock:
            self._purge()
            attempt = self._pending.get(state)
            if attempt is None or attempt["owner"] != owner or attempt.get("used"):
                raise ConnectionUnavailable(
                    "The connection request expired or belongs to another sign-in session"
                )
            attempt["used"] = True
        try:
            key = exchange_code(code, attempt["verifier"])
            metadata = read_key_budget(key)
            require_key(
                metadata, ceiling=attempt["ceiling"], unused=True, credit_only=True
            )
            models = read_models(key)
        except Exception:
            with self._lock:
                self._pending.pop(state, None)
            raise
        with self._lock:
            self._purge()
            if self._pending.get(state) is not attempt:
                raise ConnectionUnavailable(
                    "The connection request was canceled or replaced"
                )
            if len(self._connections) >= self.CAPACITY:
                raise ValueError(
                    "Provider connections are at capacity; try again later"
                )
            self.disconnect(owner=owner)
            now = self._clock()
            expiry = now + self.MAX_SECONDS
            if metadata["expires_at"]:
                expiry = min(
                    expiry,
                    datetime.fromisoformat(
                        metadata["expires_at"].replace("Z", "+00:00")
                    ).timestamp(),
                )
            connection = Connection(
                secrets.token_urlsafe(32),
                owner,
                key,
                metadata,
                models,
                attempt["ceiling"],
                expiry,
                min(expiry, now + self.IDLE_SECONDS),
                retention=attempt["retention"],
            )
            self._connections[connection.identity] = connection
            return self._public(connection)

    def _public(self, connection):
        return {
            "connected": True,
            "connection_id": connection.identity,
            "provider": "openrouter",
            **(
                {"disconnect_token": connection.disconnect_token}
                if connection.retention == "page_session"
                else {}
            ),
            "model": connection.model,
            "models": connection.models,
            "ceiling": connection.ceiling,
            "retention": connection.retention,
            "expires_at": datetime.fromtimestamp(
                connection.expires, timezone.utc
            ).isoformat(),
            "lease_expires_at": (
                datetime.fromtimestamp(connection.lease, timezone.utc).isoformat()
                if connection.retention == "page_session"
                else None
            ),
        }

    def forget(self, *, identity, token):
        # Legacy page sessions promised erasure on unload. New demo connections
        # require authenticated explicit disconnect; stale tabs cannot erase them.
        with self._lock:
            connection = self._connections.get(identity)
            if (
                connection is not None
                and connection.retention == "page_session"
                and secrets.compare_digest(
                    connection.disconnect_token.encode(), token.encode()
                )
            ):
                connection.key = ""
                del self._connections[identity]
        return {"connected": False}

    def _owned(self, owner, identity=None):
        self._purge()
        connection = next(
            (
                c
                for c in self._connections.values()
                if _same_owner(c.owner, owner, c.retention)
                and (identity is None or c.identity == identity)
            ),
            None,
        )
        if connection is None:
            raise ConnectionUnavailable(
                "Connect OpenRouter again before starting more paid work"
            )
        return connection

    def state(self, *, owner):
        with self._lock:
            try:
                return self._public(self._owned(owner))
            except ConnectionUnavailable:
                return {"connected": False}

    def heartbeat(self, *, owner):
        with self._lock:
            connection = self._owned(owner)
            if connection.retention == "page_session":
                connection.lease = min(
                    connection.expires, self._clock() + self.IDLE_SECONDS
                )
            return self._public(connection)

    def select(self, *, owner, model):
        with self._lock:
            connection = self._owned(owner)
            if model not in {row["id"] for row in connection.models}:
                raise ValueError("Choose an available model from this connection")
            connection.model = model
            return self._public(connection)

    def disconnect(self, *, owner):
        with self._lock:
            for identity, connection in list(self._connections.items()):
                if _same_owner(connection.owner, owner, connection.retention):
                    connection.key = ""
                    del self._connections[identity]
            self._pending = {
                k: v
                for k, v in self._pending.items()
                if not _same_owner(v["owner"], owner, v["retention"])
            }
            return {"connected": False}

    def binding(self, *, owner, identity):
        with self._lock:
            connection = self._owned(owner, identity)
            if not connection.model:
                raise ValueError(
                    "Choose an OpenRouter model before reviewing the objective"
                )
            return {
                "contract": "session-openrouter.v1",
                "connection_id": connection.identity,
                "provider": "openrouter",
                "model": connection.model,
                "ceiling": connection.ceiling,
                "credential_fingerprint": connection.metadata["credential_fingerprint"],
            }

    def credentials(self, *, tenant_id, principal_id, binding):
        with self._lock:
            self._purge()
            connection = self._connections.get(binding["connection_id"])
            if (
                connection is None
                or connection.owner[:2] != (tenant_id, principal_id)
                or connection.metadata["credential_fingerprint"]
                != binding["credential_fingerprint"]
                or connection.ceiling != binding["ceiling"]
                or binding["model"] not in {row["id"] for row in connection.models}
            ):
                raise ConnectionUnavailable(
                    "The run's reviewed OpenRouter connection is unavailable; no fallback key is permitted"
                )
            return {"api_key": connection.key, "model": binding["model"]}


session_connections = SessionConnections()

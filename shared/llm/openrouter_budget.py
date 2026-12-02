"""Read only the current key's budget metadata; never return raw provider data."""

from datetime import datetime, timezone
import hashlib
import json

import requests

from domain.workflow.provider_budget import KEY_FIELDS, validate_snapshot
from domain.workflow.provider_usage import charge_amount
from domain.workflow.provider_errors import ProviderMetadataUnavailable


METADATA_URL = "https://openrouter.ai/api/v1/key"


def credential_fingerprint(api_key):
    if type(api_key) is not str or not api_key:
        raise ValueError("An OpenRouter credential is required")
    return hashlib.sha256(api_key.encode()).hexdigest()


def read_key_budget(api_key):
    fingerprint = credential_fingerprint(api_key)
    response = None
    try:
        response = requests.get(
            METADATA_URL,
            headers={"Authorization": "Bearer " + api_key},
            timeout=(5, 15),
            allow_redirects=False,
            stream=True,
        )
        if response.status_code != 200:
            raise ValueError("Provider key metadata is unavailable")
        # Bound evidence parsing even if the external service returns an error page.
        content = bytearray()
        for chunk in response.iter_content(chunk_size=8192):
            content.extend(chunk)
            if len(content) > 65536:
                raise ValueError("Provider key metadata is oversized")
        body = json.loads(content, parse_float=str)
        data = body.get("data") if type(body) is dict else None
        if type(data) is not dict or not KEY_FIELDS <= data.keys():
            raise ValueError("Provider key metadata is incomplete")
        snapshot = {field: data[field] for field in KEY_FIELDS}
        for field in ("limit", "limit_remaining", "usage", "byok_usage"):
            value = snapshot[field]
            if value is None and field in {"limit", "limit_remaining"}:
                continue
            amount = charge_amount(value)
            if amount is None:
                raise ValueError("Provider key budget counter is invalid")
            snapshot[field] = amount
        snapshot.update(
            contract="openrouter-key-budget.v1",
            credential_fingerprint=fingerprint,
            observed_at=datetime.now(timezone.utc).isoformat(),
        )
        validate_snapshot(snapshot, fresh=True)
        return snapshot
    except Exception:
        # Do not chain exceptions carrying raw bodies, headers or credentials.
        raise ProviderMetadataUnavailable(
            "OpenRouter key budget metadata could not be verified"
        ) from None
    finally:
        if response is not None:
            response.close()

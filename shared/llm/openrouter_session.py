"""Fixed-origin, bounded OAuth and model catalog transport. No inference."""

import json
import re

import requests

from domain.workflow.provider_usage import charge_amount


MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}\Z")


def _json_request(method, path, *, key=None, payload=None, maximum=65536):
    response = None
    try:
        response = requests.request(
            method,
            "https://openrouter.ai/api/v1/" + path,
            headers={"Authorization": "Bearer " + key} if key else {},
            json=payload,
            timeout=(5, 20),
            allow_redirects=False,
            stream=True,
        )
        if response.status_code != 200:
            raise ValueError("Provider request rejected")
        content = bytearray()
        for chunk in response.iter_content(chunk_size=8192):
            content.extend(chunk)
            if len(content) > maximum:
                raise ValueError("Provider response too large")
        result = json.loads(content, parse_float=str)
        if type(result) is not dict:
            raise ValueError("Provider response invalid")
        return result
    except Exception:
        raise ValueError(
            "OpenRouter connection could not be verified. Try connecting again."
        ) from None
    finally:
        if response is not None:
            response.close()


def exchange_code(code, verifier):
    result = _json_request(
        "POST",
        "auth/keys",
        payload={
            "code": code,
            "code_verifier": verifier,
            "code_challenge_method": "S256",
        },
    )
    key = result.get("key")
    if type(key) is not str or not re.fullmatch(r"sk-or-v1-[a-f0-9]{64}", key):
        raise ValueError("OpenRouter returned an invalid execution credential")
    return key


def read_models(key):
    result = _json_request("GET", "models/user", key=key, maximum=4 * 1024 * 1024)
    rows = result.get("data")
    if type(rows) is not list or len(rows) > 5000:
        raise ValueError("OpenRouter model catalog is unavailable")
    models = {}
    for row in rows:
        if type(row) is not dict:
            continue
        identity, name = row.get("id"), row.get("name")
        architecture = row.get("architecture") or {}
        if (
            type(identity) is not str
            or not MODEL_ID.fullmatch(identity)
            or type(name) is not str
            or not 1 <= len(name) <= 200
            or type(architecture) is not dict
            or type(architecture.get("input_modalities")) is not list
            or type(architecture.get("output_modalities")) is not list
            or "text" not in architecture.get("input_modalities", [])
            or "text" not in architecture.get("output_modalities", [])
        ):
            continue
        pricing = row.get("pricing")
        pricing = pricing if type(pricing) is dict else {}
        models[identity] = {
            "id": identity,
            "name": name,
            "prompt_price": charge_amount(pricing.get("prompt")),
            "completion_price": charge_amount(pricing.get("completion")),
        }
    if not models:
        raise ValueError("No text models are available for this OpenRouter connection")
    return sorted(models.values(), key=lambda row: (row["name"].lower(), row["id"]))

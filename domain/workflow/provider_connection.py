"""Public run pins contain credential identity, never the credential itself."""

import re

from domain.workflow.provider_budget import credit_ceiling, FINGERPRINT


def validate_provider_binding(binding):
    fields = {
        "contract",
        "connection_id",
        "provider",
        "model",
        "ceiling",
        "credential_fingerprint",
    }
    if type(binding) is not dict or set(binding) != fields:
        raise ValueError("The reviewed provider connection is invalid")
    if (
        binding["contract"] != "session-openrouter.v1"
        or binding["provider"] != "openrouter"
    ):
        raise ValueError("The reviewed provider connection is unsupported")
    for name in ("connection_id", "model", "credential_fingerprint", "ceiling"):
        if type(binding[name]) is not str:
            raise ValueError("The reviewed provider connection is invalid")
    if (
        not re.fullmatch(r"[A-Za-z0-9_-]{32,64}", binding["connection_id"])
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}", binding["model"])
        or not FINGERPRINT.fullmatch(binding["credential_fingerprint"])
        or credit_ceiling(binding["ceiling"]) != binding["ceiling"]
    ):
        raise ValueError("The reviewed provider connection is invalid")
    return binding

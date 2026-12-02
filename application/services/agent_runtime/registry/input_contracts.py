from __future__ import annotations

from typing import Any, Dict, Mapping



def default_input_properties(defaults: Mapping[str, Any]) -> Dict[str, Any]:
    return {key: _property_for_value(value) for key, value in defaults.items()}


def object_schema(
    *, required: tuple[str, ...], properties: Dict[str, Any]
) -> Dict[str, Any]:
    return {
        "type": "object",
        "required": list(required),
        "properties": properties,
        "additionalProperties": True,
    }


def _property_for_value(value: Any) -> Dict[str, Any]:
    if isinstance(value, bool):
        return {"type": "boolean", "default": value}
    if isinstance(value, int):
        return {"type": "integer", "default": value}
    if isinstance(value, float):
        return {"type": "number", "default": value}
    return {"type": "string", "default": value}


__all__ = ["default_input_properties", "object_schema"]

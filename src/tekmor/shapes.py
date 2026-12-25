"""The shapes of JSON that a model is asked to reply in."""

from __future__ import annotations

from typing import Any

Shape = dict[str, Any]

TEXT: Shape = {"type": "string"}
NUMBER: Shape = {"type": "integer"}
YES_OR_NO: Shape = {"type": "boolean"}


def many(shape: Shape) -> Shape:
    return {"type": "array", "items": shape}


def parts(**shapes: Shape) -> Shape:
    """An object with exactly these parts."""
    return {
        "type": "object",
        "properties": shapes,
        "required": list(shapes),
        "additionalProperties": False,
    }

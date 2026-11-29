"""JSON conversion for API responses and tool results."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from pydantic import BaseModel


def to_public(value):
    if isinstance(value, BaseModel):
        return to_public(value.model_dump(by_alias=True))
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
    if isinstance(value, dict):
        return {str(key): to_public(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_public(item) for item in value]
    return value

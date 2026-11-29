"""Decimal helpers.

Damage packets are quantized to 8 decimal places after the full formula so
repeating target shares cannot drift across a casualty threshold. Health,
unit counts, and displayed numbers are the only other rounding points.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP, getcontext

getcontext().prec = 50

DAMAGE_QUANTUM = Decimal("0.00000001")


def D(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool) or value is None:
        raise TypeError(f"Cannot convert {value!r} to Decimal.")
    if isinstance(value, int):
        return Decimal(value)
    return Decimal(str(value))


def quantize_damage(value: Decimal) -> Decimal:
    return D(value).quantize(DAMAGE_QUANTUM, rounding=ROUND_HALF_UP)


def ceil_units(health: Decimal, health_per_unit: Decimal) -> int:
    if health <= 0:
        return 0
    return int((health / health_per_unit).to_integral_value(rounding=ROUND_CEILING))

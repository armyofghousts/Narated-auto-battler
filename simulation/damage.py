"""Normal attack damage formula."""

from __future__ import annotations

from decimal import Decimal

from simulation.precision import D, quantize_damage


def calculate_normal_damage(
    attack: int | Decimal,
    defense: int | Decimal,
    attacker_count: int,
    target_share: Decimal,
    multiplier: Decimal,
    minimum_base: int | Decimal = 1,
) -> Decimal:
    """Return quantized damage for one attacker group against one target.

    Zero attack always deals 0. Otherwise the base is at least ``minimum_base``
    before percentage modifiers are applied. The final value may be below 1.
    """
    if D(attack) <= 0 or attacker_count <= 0 or D(target_share) <= 0:
        return D(0)
    base = max(D(minimum_base), D(attack) - D(defense))
    raw = base * D(attacker_count) * D(target_share) * D(multiplier)
    return quantize_damage(raw)

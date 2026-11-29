"""Target line selection and cavalry flanking."""

from __future__ import annotations

from decimal import Decimal

from simulation.groups import Group
from simulation.precision import D


def combat_role(group: Group) -> str | None:
    """Return the active combat role, including Lothern Sea Guard's switch."""
    types = set(group.types)
    if group.attack <= 0 and "flying" not in types and "artillery" not in types and "ranged_infantry" not in types:
        return None
    if "flying" in types:
        return "flying"
    if "artillery" in types:
        return "artillery"
    hybrid = "ranged_infantry" in types and "spear_infantry" in types
    if hybrid:
        return "spear_melee" if group.current_line == 1 else "ranged"
    if "ranged_infantry" in types:
        return "ranged"
    if "cavalry" in types:
        return "cavalry"
    if group.attack <= 0:
        return None
    return "melee"


def living_by_line(groups: list[Group]) -> dict[int, list[Group]]:
    lines: dict[int, list[Group]] = {1: [], 2: [], 3: []}
    for group in groups:
        if group.alive and group.total_health > 0:
            lines[group.current_line].append(group)
    for line in lines.values():
        line.sort(key=lambda item: item.unit_id)
    return lines


def cavalry_model_count(groups: list[Group]) -> int:
    return sum(group.current_count for group in groups if group.alive and "cavalry" in group.types)


def frontline_model_count(groups: list[Group]) -> int:
    return sum(
        group.current_count for group in groups if group.alive and group.current_line == 1
    )


def flanking_active(own: list[Group], enemy: list[Group]) -> bool:
    return 2 * cavalry_model_count(own) > frontline_model_count(enemy)


def has_target(group: Group, enemy: list[Group]) -> bool:
    role = combat_role(group)
    if role is None or group.attack <= 0 or not group.alive:
        return False
    lines = living_by_line(enemy)
    if role in ("melee", "spear_melee", "cavalry"):
        return group.current_line == 1 and bool(lines[1])
    if role == "ranged":
        return bool(lines[1])
    if role == "artillery":
        return bool(lines[1] or lines[2])
    if role == "flying":
        return bool(lines[1] or lines[2] or lines[3])
    return False


def attack_allocations(
    group: Group,
    enemy: list[Group],
    flanking: bool,
    flank_share: Decimal,
) -> list[tuple[Decimal, list[Group]]]:
    """Return (fraction of this attacker's strikes, target groups) pairs."""
    role = combat_role(group)
    if role is None or not group.alive or group.attack <= 0:
        return []
    if role in ("melee", "spear_melee", "cavalry") and group.current_line != 1:
        return []
    lines = living_by_line(enemy)
    if role in ("melee", "spear_melee", "ranged"):
        return [(D(1), lines[1])] if lines[1] else []
    if role == "cavalry":
        if flanking and lines[2]:
            return [(flank_share, lines[1]), (D(1) - flank_share, lines[2])]
        return [(D(1), lines[1])] if lines[1] else []
    if role == "artillery":
        combined = lines[1] + lines[2]
        return [(D(1), combined)] if combined else []
    if role == "flying":
        rear = lines[2] + lines[3]
        if rear:
            return [(D(1), rear)]
        return [(D(1), lines[1])] if lines[1] else []
    return []


def normalize_lines(groups: list[Group]) -> bool:
    """Move empty front lines forward. Returns True when any unit changes line."""
    moved = False
    while True:
        if any(group.alive and group.current_line == 1 for group in groups):
            return moved
        if not any(group.alive and group.current_line > 1 for group in groups):
            return moved
        for group in groups:
            if group.alive and group.current_line > 1:
                group.current_line -= 1
        moved = True

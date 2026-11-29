"""Spell effects. Direct magical damage bypasses combat modifiers."""

from __future__ import annotations

from decimal import Decimal

from models.spell import SpellDef
from simulation.catalog import Catalog
from simulation.groups import Group
from simulation.precision import D


def living_mage(groups: list[Group]) -> bool:
    return any(group.alive and "mage" in group.types for group in groups)


def active_spell(spell_id: str | None, groups: list[Group], catalog: Catalog) -> SpellDef | None:
    if not spell_id or not living_mage(groups):
        return None
    return catalog.spell(spell_id)


def spell_changes_state(spell: SpellDef | None, groups: list[Group]) -> bool:
    if spell is None:
        return False
    effect = spell.effect.get("type")
    if effect in ("magical_damage_line", "magical_damage_group", "summon"):
        return True
    if effect == "heal":
        return any(group.heal_room() > 0 for group in groups if group.alive)
    return False


def apply_opening_spell(
    groups: list[Group],
    spell: SpellDef | None,
    catalog: Catalog,
) -> list[dict]:
    """Healing and summoning. Returns event payloads; the battle assigns the round."""
    if spell is None:
        return []
    effect = spell.effect
    if effect.get("type") == "summon":
        return [_summon(groups, effect, catalog)]
    if effect.get("type") == "heal":
        return _heal(groups, D(effect["amount"]))
    return []


def _summon(groups: list[Group], effect: dict, catalog: Catalog) -> dict:
    unit = catalog.unit(effect["unitId"])
    if unit is None:
        raise RuntimeError(f"Summon spell references unknown unit {effect['unitId']}.")
    quantity = int(effect["quantity"])
    added = unit.health * quantity
    existing = next((group for group in groups if group.unit_id == unit.id), None)
    if existing is None:
        existing = Group.create(unit, 0)
        groups.append(existing)
    was_alive = existing.alive
    existing.summoned_health += D(added)
    existing.summoned_total += quantity
    if not was_alive:
        existing.current_line = unit.line
    return {
        "type": "units_summoned",
        "unitId": unit.id,
        "message": f"{quantity} {unit.name} are summoned.",
        "data": {"quantity": quantity, "unitId": unit.id, "healthAdded": added},
    }


def _heal(groups: list[Group], amount: Decimal) -> list[dict]:
    events = []
    for group in sorted(groups, key=lambda item: item.unit_id):
        if not group.alive:
            continue
        resurrected = group.apply_heal(amount)
        if resurrected > 0:
            events.append(
                {
                    "type": "units_resurrected",
                    "unitId": group.unit_id,
                    "message": f"Healing restores {resurrected} {group.name}.",
                    "data": {"quantity": resurrected, "unitId": group.unit_id},
                }
            )
    return events


def queue_magical_damage(
    spell: SpellDef | None,
    enemy: list[Group],
    pending: dict[int, Decimal],
) -> list[dict]:
    if spell is None:
        return []
    effect = spell.effect
    if effect.get("type") == "magical_damage_line":
        return _damage_line(spell, enemy, pending, D(effect["damage"]))
    if effect.get("type") == "magical_damage_group":
        return _damage_group(spell, enemy, pending, D(effect["damage"]))
    return []


def _damage_line(spell: SpellDef, enemy: list[Group], pending: dict[int, Decimal], damage: Decimal) -> list[dict]:
    totals = {1: D(0), 2: D(0), 3: D(0)}
    members: dict[int, list[Group]] = {1: [], 2: [], 3: []}
    for group in enemy:
        if group.alive and group.total_health > 0:
            totals[group.current_line] += group.total_health
            members[group.current_line].append(group)
    best_line = None
    best_health = D(0)
    for line in (1, 2, 3):
        if totals[line] > best_health:
            best_health = totals[line]
            best_line = line
    if best_line is None:
        return []
    targets = members[best_line]
    for group in targets:
        pending[id(group)] = pending.get(id(group), D(0)) + damage
    unit_ids = sorted(group.unit_id for group in targets)
    return [
        {
            "type": "magical_damage_dealt",
            "unitId": None,
            "message": (
                f"{spell.name} deals { _num(damage) } magical damage to each living group "
                f"in enemy line {best_line}."
            ),
            "data": {
                "spellId": spell.id,
                "damage": _num(damage),
                "line": best_line,
                "unitIds": unit_ids,
            },
        }
    ]


def _damage_group(spell: SpellDef, enemy: list[Group], pending: dict[int, Decimal], damage: Decimal) -> list[dict]:
    living = [group for group in enemy if group.alive and group.total_health > 0]
    if not living:
        return []
    target = min(living, key=lambda group: (-group.total_health, group.current_line, group.unit_id))
    pending[id(target)] = pending.get(id(target), D(0)) + damage
    return [
        {
            "type": "magical_damage_dealt",
            "unitId": target.unit_id,
            "message": f"{spell.name} deals { _num(damage) } magical damage to {target.name}.",
            "data": {
                "spellId": spell.id,
                "damage": _num(damage),
                "line": target.current_line,
                "unitIds": [target.unit_id],
            },
        }
    ]


def _num(value: Decimal) -> int | Decimal:
    if value == value.to_integral_value():
        return int(value)
    return value

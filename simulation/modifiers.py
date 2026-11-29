"""Combat modifier stacking. Identical traits are applied once."""

from __future__ import annotations

from decimal import Decimal

from models.spell import SpellDef
from simulation.catalog import ModifierRules
from simulation.groups import Group
from simulation.precision import D
from simulation.targeting import combat_role


def _effect(spell: SpellDef | None) -> dict | None:
    if spell is None:
        return None
    return spell.effect


def defense_multiplier(attacker_spell: SpellDef | None) -> Decimal:
    effect = _effect(attacker_spell)
    if effect and effect.get("type") == "enemy_defense_multiplier":
        return D(effect["multiplier"])
    return D(1)


def curse_multiplier(defender_spell: SpellDef | None) -> Decimal:
    effect = _effect(defender_spell)
    if effect and effect.get("type") == "enemy_damage_multiplier":
        return D(effect["multiplier"])
    return D(1)


def incoming_spell_multiplier(defender_spell: SpellDef | None) -> Decimal:
    effect = _effect(defender_spell)
    if effect and effect.get("type") == "incoming_multiplier":
        return D(effect["multiplier"])
    return D(1)


def grants_armored(defender_spell: SpellDef | None) -> bool:
    effect = _effect(defender_spell)
    return bool(effect and effect.get("type") == "grant_armored")


def offense_spell_multiplier(attacker: Group, role: str | None, spell: SpellDef | None) -> Decimal:
    effect = _effect(spell)
    if not effect or effect.get("type") != "damage_multiplier" or role is None:
        return D(1)
    target = effect.get("target")
    multiplier = D(effect["multiplier"])
    types = set(attacker.types)
    if target == "all_normal":
        return multiplier
    if target == "artillery" and "artillery" in types:
        return multiplier
    if target == "ranged_role" and role == "ranged":
        return multiplier
    if target == "sword_and_spear" and ("sword_infantry" in types or "spear_infantry" in types):
        return multiplier
    return D(1)


def fanaticism_active(group: Group, allies: list[Group]) -> bool:
    if "fanaticism" not in group.types or not group.alive:
        return False
    for other in allies:
        if other.unit_id == group.unit_id or not other.alive:
            continue
        if other.current_line == group.current_line:
            return True
    return False


def versus_cavalry_or_monster(attacker: Group, target: Group, role: str | None, rules: ModifierRules) -> Decimal:
    if role is None:
        return D(1)
    if "cavalry" not in target.types and "monster" not in target.types:
        return D(1)
    if role == "spear_melee":
        return rules.spear_vs
    if role == "melee" and "spear_infantry" in attacker.types and "ranged_infantry" not in attacker.types:
        return rules.spear_vs
    if role == "melee" and "sword_infantry" in attacker.types:
        return rules.sword_vs
    return D(1)


def damage_multiplier(
    attacker: Group,
    target: Group,
    allies: list[Group],
    attacker_spell: SpellDef | None,
    defender_spell: SpellDef | None,
    rules: ModifierRules,
) -> Decimal:
    role = combat_role(attacker)
    multiplier = D(1)
    multiplier *= versus_cavalry_or_monster(attacker, target, role, rules)
    if fanaticism_active(attacker, allies):
        multiplier *= rules.fanaticism
    multiplier *= offense_spell_multiplier(attacker, role, attacker_spell)
    multiplier *= curse_multiplier(defender_spell)
    armored = "armored" in target.types or (
        grants_armored(defender_spell)
        and ("sword_infantry" in target.types or "spear_infantry" in target.types)
    )
    if armored and "armor_piercing" not in attacker.types:
        multiplier *= rules.armored
    if "shielded" in target.types and role == "ranged":
        multiplier *= rules.shielded
    multiplier *= incoming_spell_multiplier(defender_spell)
    return multiplier

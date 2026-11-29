"""Deterministic budget fitting for armies proposed by the model.

The model chooses unit types, spells, and the shape of the army. Python
calculates the cost, scales quantities into the budget, and writes a strategy
sentence that names the army actually returned.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from models.agent import ArmyBuildOutput
from models.army import Army
from models.spell import SpellDef
from models.unit import UnitDef
from simulation.army import army_point_cost, interpret_army
from simulation.catalog import Catalog, get_catalog


def minimum_spend(budget: int) -> int:
    """Smallest whole-point cost that reaches 95% of the budget."""
    return (budget * 95 + 99) // 100


@dataclass
class Restrictions:
    exclusive: bool = False
    only: set[str] = field(default_factory=set)
    forbidden: set[str] = field(default_factory=set)
    required: set[str] = field(default_factory=set)


@dataclass
class FitResult:
    army: ArmyBuildOutput | None
    errors: list[str]


def fit_proposal(
    output: ArmyBuildOutput,
    *,
    budget: int,
    faction: str,
    user_strategy: str = "",
    enemy: Army | None = None,
    catalog: Catalog | None = None,
) -> FitResult:
    """Return a legal army near the budget, or the hard errors Python will not guess through."""
    catalog = catalog or get_catalog()
    if output.faction != faction:
        return FitResult(None, [f"The faction must stay {faction}."])

    quantities, order, errors = _collect_units(output, faction, catalog)
    if errors:
        return FitResult(None, errors)

    restrictions = parse_restrictions(user_strategy, catalog.units_for(faction))
    _apply_restrictions(quantities, order, restrictions, faction, catalog)
    if not any(quantity > 0 for quantity in quantities.values()):
        return FitResult(None, ["An army must contain at least one unit."])

    spell_id = _compatible_spell(output.spell_id, faction, catalog)
    if output.spell_id and spell_id is None:
        spell = catalog.spell(output.spell_id)
        if spell is None:
            return FitResult(None, [f"Unknown spell id '{output.spell_id}'."])
        return FitResult(None, [f"{spell.name} belongs to {spell.faction}, not {faction}."])

    if _cost(quantities, catalog) > budget:
        _shrink(quantities, budget, restrictions, catalog)
    if not any(quantity > 0 for quantity in quantities.values()):
        return FitResult(None, [f"The proposed units cannot fit in the budget of {budget}."])

    threats = _enemy_threats(enemy, catalog)
    _grow(quantities, order, budget, faction, restrictions, threats, catalog)
    spell_id = _reconcile_spell(quantities, order, spell_id, budget, faction, restrictions, threats, catalog)

    built = _build_output(
        faction=faction,
        quantities=quantities,
        order=order,
        spell_id=spell_id,
        budget=budget,
        model_strategy=output.strategy,
        catalog=catalog,
    )
    if built is None:
        return FitResult(None, [f"The proposed units cannot fit in the budget of {budget}."])
    return FitResult(built, [])


def parse_restrictions(strategy: str, units: list[UnitDef]) -> Restrictions:
    """Read explicit unit limits from the user's strategy. General advice is not a limit."""
    restrictions = Restrictions()
    if not strategy or not strategy.strip():
        return restrictions
    for sentence in re.split(r"[.!?\n]", strategy):
        found = _mentions(sentence, units)
        if not found:
            continue
        lowered = sentence.lower()
        if re.search(r"\b(do not|don't|dont|never|without|avoid|no)\b", lowered):
            restrictions.forbidden.update(found)
            continue
        if re.search(r"\b(only|just)\b", lowered):
            restrictions.exclusive = True
            restrictions.only.update(found)
            continue
        if re.search(r"\b(if points remain|optionally|optional|may add|can add)\b", lowered):
            continue
        if re.search(r"\b(must|include|use|using)\b", lowered):
            restrictions.required.update(found)
    restrictions.only -= restrictions.forbidden
    restrictions.required -= restrictions.forbidden
    if restrictions.exclusive:
        restrictions.required.update(restrictions.only)
    return restrictions


def describe_army(
    *,
    faction: str,
    units: list[tuple[str, int]],
    spell_id: str | None,
    budget: int,
    cost: int,
    catalog: Catalog | None = None,
) -> str:
    catalog = catalog or get_catalog()
    names = []
    for unit_id, quantity in units:
        unit = catalog.unit(unit_id)
        label = unit.name if unit is not None else unit_id
        names.append(f"{quantity} {label}")
    if not names:
        roster = "No units"
    elif len(names) == 1:
        roster = names[0]
    else:
        roster = ", ".join(names[:-1]) + f" and {names[-1]}"
    text = f"{roster}. Cost {cost} of {budget} points."
    if spell_id:
        spell = catalog.spell(spell_id)
        if spell is not None:
            text += f" The mage uses {spell.name}."
    return text


def strategy_matches_army(text: str, army: ArmyBuildOutput, faction: str, catalog: Catalog | None = None) -> bool:
    """True when the text does not name a unit or spell that is absent from the army."""
    catalog = catalog or get_catalog()
    if not text or not text.strip():
        return False
    present = {unit.unit_id for unit in army.units if unit.quantity > 0}
    mentioned = set(_mentions(text, catalog.units_for(faction)))
    if not mentioned <= present:
        return False
    lowered = text.lower()
    for spell in catalog.spells_for(faction):
        if spell.name.lower() in lowered and spell.id != army.spell_id:
            return False
    cleaned = text
    for unit in army.units:
        if unit.quantity <= 0:
            continue
        spec = catalog.unit(unit.unit_id)
        if spec is None:
            continue
        pattern = re.compile(rf"(\d+)\s+{re.escape(spec.name)}", re.IGNORECASE)
        for match in pattern.finditer(text):
            if int(match.group(1)) != unit.quantity:
                return False
        cleaned = pattern.sub(spec.name, cleaned)
    cleaned = re.sub(rf"\b{army.total_points}\b", "", cleaned)
    if re.search(r"\b\d{2,}\b", cleaned):
        return False
    return True


def proposal_signature(output: ArmyBuildOutput) -> tuple:
    units = tuple(sorted((unit.unit_id, unit.quantity) for unit in output.units))
    return (output.faction, output.spell_id, units)


def _collect_units(
    output: ArmyBuildOutput, faction: str, catalog: Catalog
) -> tuple[dict[str, int], list[str], list[str]]:
    quantities: dict[str, int] = {}
    order: list[str] = []
    errors: list[str] = []
    mages: list[str] = []
    for entry in output.units:
        if entry.quantity <= 0:
            continue
        spec = catalog.unit(entry.unit_id)
        if spec is None:
            errors.append(f"Unknown unit id '{entry.unit_id}'.")
            continue
        if spec.faction != faction:
            errors.append(f"{spec.name} belongs to {spec.faction}, not {faction}.")
            continue
        if entry.unit_id not in quantities:
            order.append(entry.unit_id)
        quantities[entry.unit_id] = quantities.get(entry.unit_id, 0) + entry.quantity
        if spec.is_mage:
            mages.append(entry.unit_id)
    if errors:
        return {}, [], errors
    if len(mages) > 1:
        keep = mages[0]
        for unit_id in mages[1:]:
            quantities.pop(unit_id, None)
            if unit_id in order:
                order.remove(unit_id)
        quantities[keep] = 1
    elif mages:
        quantities[mages[0]] = 1
    return quantities, order, []


def _apply_restrictions(
    quantities: dict[str, int],
    order: list[str],
    restrictions: Restrictions,
    faction: str,
    catalog: Catalog,
) -> None:
    for unit_id in list(quantities):
        if unit_id in restrictions.forbidden:
            quantities.pop(unit_id, None)
            if unit_id in order:
                order.remove(unit_id)
        elif restrictions.exclusive and unit_id not in restrictions.only:
            quantities.pop(unit_id, None)
            if unit_id in order:
                order.remove(unit_id)
    for unit_id in restrictions.required:
        spec = catalog.unit(unit_id)
        if spec is None or spec.faction != faction or unit_id in restrictions.forbidden:
            continue
        if restrictions.exclusive and unit_id not in restrictions.only:
            continue
        if quantities.get(unit_id, 0) <= 0:
            quantities[unit_id] = 1
            if unit_id not in order:
                order.append(unit_id)
        elif spec.is_mage:
            quantities[unit_id] = 1


def _shrink(
    quantities: dict[str, int],
    budget: int,
    restrictions: Restrictions,
    catalog: Catalog,
) -> None:
    original = {unit_id: quantity for unit_id, quantity in quantities.items() if quantity > 0}
    floors = _floors(original, budget, restrictions, catalog)
    quantities.clear()
    quantities.update(floors)
    remaining = budget - _cost(quantities, catalog)
    expandable = [unit_id for unit_id in floors if not _is_mage(unit_id, catalog)]
    while remaining > 0 and expandable:
        choices = []
        for unit_id in expandable:
            room = original.get(unit_id, 0) - quantities.get(unit_id, 0)
            price = _price(unit_id, catalog)
            if room <= 0 or price <= 0 or price > remaining:
                continue
            target = original[unit_id] / max(sum(original.values()), 1)
            current_total = max(sum(quantities.values()), 1)
            current = quantities.get(unit_id, 0) / current_total
            choices.append((target - current, unit_id))
        if not choices:
            break
        choices.sort(reverse=True)
        chosen = choices[0][1]
        quantities[chosen] = quantities.get(chosen, 0) + 1
        remaining -= _price(chosen, catalog)


def _floors(
    original: dict[str, int],
    budget: int,
    restrictions: Restrictions,
    catalog: Catalog,
) -> dict[str, int]:
    chosen = [unit_id for unit_id, quantity in original.items() if quantity > 0]
    if _set_cost(chosen, catalog) <= budget:
        return {unit_id: 1 for unit_id in chosen}

    def keep_score(unit_id: str) -> tuple:
        unit = catalog.unit(unit_id)
        assert unit is not None
        return (
            unit_id in restrictions.required,
            unit.line == 1 and not unit.is_mage,
            not unit.is_mage,
            -unit.cost,
        )

    while chosen and _set_cost(chosen, catalog) > budget:
        chosen.sort(key=keep_score)
        chosen.pop(0)
    return {unit_id: 1 for unit_id in chosen}


def _grow(
    quantities: dict[str, int],
    order: list[str],
    budget: int,
    faction: str,
    restrictions: Restrictions,
    threats: set[str],
    catalog: Catalog,
) -> None:
    _make_room_for_front(quantities, order, budget, faction, restrictions, threats, catalog)
    floor = minimum_spend(budget)
    guard = 0
    while _cost(quantities, catalog) < floor and guard <= budget:
        guard += 1
        if _needs_front(quantities, catalog) and _add_new(
            quantities, order, budget, faction, restrictions, threats, catalog, front_only=True
        ):
            continue
        if _reinforce_front(quantities, budget, catalog):
            continue
        if _increment_existing(quantities, budget, catalog):
            continue
        if _add_new(quantities, order, budget, faction, restrictions, threats, catalog, front_only=False):
            continue
        break
    while _increment_existing(quantities, budget, catalog):
        pass
    if _needs_front(quantities, catalog):
        _add_new(quantities, order, budget, faction, restrictions, threats, catalog, front_only=True)


def _increment_existing(quantities: dict[str, int], budget: int, catalog: Catalog) -> bool:
    remaining = budget - _cost(quantities, catalog)
    best: tuple[float, str] | None = None
    for unit_id, quantity in quantities.items():
        if quantity <= 0 or _is_mage(unit_id, catalog):
            continue
        price = _price(unit_id, catalog)
        if price <= 0 or price > remaining:
            continue
        unit = catalog.unit(unit_id)
        assert unit is not None
        score = float(quantity * price)
        if best is None or score > best[0]:
            best = (score, unit_id)
    if best is None:
        return False
    quantities[best[1]] += 1
    return True


def _make_room_for_front(
    quantities: dict[str, int],
    order: list[str],
    budget: int,
    faction: str,
    restrictions: Restrictions,
    threats: set[str],
    catalog: Catalog,
) -> None:
    """Free enough points for a front line when the proposal is only rear units."""
    if not _needs_front(quantities, catalog):
        return
    price = _cheapest_front_price(faction, restrictions, catalog)
    if price is None or price > budget:
        return
    while budget - _cost(quantities, catalog) < price:
        reducible = [
            unit_id
            for unit_id, quantity in quantities.items()
            if quantity > 1 and _is_rear(unit_id, catalog)
        ]
        if not reducible:
            return
        victim = max(reducible, key=lambda unit_id: quantities[unit_id] * _price(unit_id, catalog))
        quantities[victim] -= 1
    _add_new(quantities, order, budget, faction, restrictions, threats, catalog, front_only=True)


def _cheapest_front_price(faction: str, restrictions: Restrictions, catalog: Catalog) -> int | None:
    prices = []
    for unit in catalog.units_for(faction):
        if unit.is_mage or "front" not in _unit_roles(unit) or unit.cost <= 0:
            continue
        if unit.id in restrictions.forbidden:
            continue
        if restrictions.exclusive and unit.id not in restrictions.only:
            continue
        prices.append(unit.cost)
    return min(prices) if prices else None


def _reinforce_front(quantities: dict[str, int], budget: int, catalog: Catalog) -> bool:
    """Keep a few front-line models in front of ranged units and artillery."""
    if not any(_is_rear(unit_id, catalog) for unit_id, quantity in quantities.items() if quantity > 0):
        return False
    fronts = [
        unit_id
        for unit_id, quantity in quantities.items()
        if quantity > 0 and _is_front(unit_id, catalog)
    ]
    if not fronts:
        return False
    if sum(quantities[unit_id] for unit_id in fronts) >= 3:
        return False
    remaining = budget - _cost(quantities, catalog)
    affordable = [unit_id for unit_id in fronts if 0 < _price(unit_id, catalog) <= remaining]
    if not affordable:
        return False
    chosen = max(affordable, key=lambda unit_id: quantities[unit_id])
    quantities[chosen] += 1
    return True


def _add_new(
    quantities: dict[str, int],
    order: list[str],
    budget: int,
    faction: str,
    restrictions: Restrictions,
    threats: set[str],
    catalog: Catalog,
    *,
    front_only: bool,
) -> bool:
    remaining = budget - _cost(quantities, catalog)
    present = {unit_id for unit_id, quantity in quantities.items() if quantity > 0}
    present_roles = _roles_of(present, catalog)
    best: tuple[float, str] | None = None
    for unit in catalog.units_for(faction):
        if unit.id in present or unit.is_mage or unit.cost <= 0 or unit.cost > remaining:
            continue
        if unit.id in restrictions.forbidden:
            continue
        if restrictions.exclusive and unit.id not in restrictions.only:
            continue
        roles = _unit_roles(unit)
        if front_only and "front" not in roles:
            continue
        score = unit.attack / unit.cost
        if "front" not in present_roles and "front" in roles and "flying" not in roles:
            score += 8
        if "front" in present_roles and "ranged" not in present_roles and "artillery" not in present_roles:
            if "ranged" in roles or "artillery" in roles:
                score += 3
        if threats.intersection({"cavalry", "monster"}) and "spear" in roles:
            score += 4
        if best is None or score > best[0]:
            best = (score, unit.id)
    if best is None:
        return False
    quantities[best[1]] = quantities.get(best[1], 0) + 1
    if best[1] not in order:
        order.append(best[1])
    return True


def _reconcile_spell(
    quantities: dict[str, int],
    order: list[str],
    spell_id: str | None,
    budget: int,
    faction: str,
    restrictions: Restrictions,
    threats: set[str],
    catalog: Catalog,
) -> str | None:
    if spell_id and not _has_mage(quantities, catalog):
        spell_id = None
    spell = catalog.spell(spell_id) if spell_id else None
    if spell is not None and _spell_helps(spell, quantities, catalog):
        return spell_id
    removed_mage = False
    for unit_id in list(quantities):
        if not _is_mage(unit_id, catalog) or unit_id in restrictions.required:
            continue
        quantities.pop(unit_id, None)
        if unit_id in order:
            order.remove(unit_id)
        removed_mage = True
    if removed_mage:
        _grow(quantities, order, budget, faction, restrictions, threats, catalog)
    return None


def _spell_helps(spell: SpellDef, quantities: dict[str, int], catalog: Catalog) -> bool:
    effect = spell.effect
    kind = effect.get("type")
    troops = [
        catalog.unit(unit_id)
        for unit_id, quantity in quantities.items()
        if quantity > 0 and catalog.unit(unit_id) is not None and not catalog.unit(unit_id).is_mage
    ]
    troops = [unit for unit in troops if unit is not None]
    if kind in {
        "magical_damage_line",
        "magical_damage_group",
        "incoming_multiplier",
        "enemy_damage_multiplier",
        "enemy_defense_multiplier",
        "summon",
        "heal",
    }:
        return True
    if kind == "grant_armored":
        return any("sword_infantry" in unit.types or "spear_infantry" in unit.types for unit in troops)
    if kind == "damage_multiplier":
        target = effect.get("target")
        if target == "all_normal":
            return any(unit.attack > 0 for unit in troops)
        if target == "artillery":
            return any("artillery" in unit.types for unit in troops)
        if target == "ranged_role":
            return any("ranged_infantry" in unit.types for unit in troops)
        if target == "sword_and_spear":
            return any("sword_infantry" in unit.types or "spear_infantry" in unit.types for unit in troops)
    return False


def _compatible_spell(spell_id: str | None, faction: str, catalog: Catalog) -> str | None:
    if not spell_id:
        return None
    spell = catalog.spell(spell_id)
    if spell is None or spell.faction != faction:
        return None
    return spell_id


def _build_output(
    *,
    faction: str,
    quantities: dict[str, int],
    order: list[str],
    spell_id: str | None,
    budget: int,
    model_strategy: str,
    catalog: Catalog,
) -> ArmyBuildOutput | None:
    ordered = [unit_id for unit_id in order if quantities.get(unit_id, 0) > 0]
    for unit_id, quantity in quantities.items():
        if quantity > 0 and unit_id not in ordered:
            ordered.append(unit_id)
    units = [(unit_id, quantities[unit_id]) for unit_id in ordered]
    if not units:
        return None
    cost = sum(_price(unit_id, catalog) * quantity for unit_id, quantity in units)
    if cost > budget:
        return None
    factual = describe_army(
        faction=faction, units=units, spell_id=spell_id, budget=budget, cost=cost, catalog=catalog
    )
    draft = ArmyBuildOutput.model_validate(
        {
            "faction": faction,
            "units": [{"unitId": unit_id, "quantity": quantity} for unit_id, quantity in units],
            "spellId": spell_id,
            "totalPoints": cost,
            "strategy": factual,
        }
    )
    if strategy_matches_army(model_strategy, draft, faction, catalog):
        extra = model_strategy.strip()
        if extra and extra not in factual:
            draft.strategy = f"{factual} {extra}"
    army, errors = interpret_army(
        {
            "faction": draft.faction,
            "units": [{"unitId": unit.unit_id, "quantity": unit.quantity} for unit in draft.units],
            "spellId": draft.spell_id,
        },
        budget=budget,
    )
    if army is None or errors or army_point_cost(army, catalog) != draft.total_points:
        return None
    return draft


def _mentions(text: str, units: list[UnitDef]) -> list[str]:
    if not text:
        return []
    aliases: list[tuple[str, str]] = []
    last_words: dict[str, list[str]] = {}
    for unit in units:
        aliases.append((unit.name, unit.id))
        parts = unit.name.split()
        if len(parts) > 1:
            last_words.setdefault(parts[-1].lower(), []).append(unit.id)
    for word, unit_ids in last_words.items():
        if len(unit_ids) == 1 and len(word) >= 5:
            aliases.append((word, unit_ids[0]))
    aliases.sort(key=lambda item: len(item[0]), reverse=True)
    occupied = [False] * len(text)
    lowered = text.lower()
    found: list[tuple[int, str]] = []
    for alias, unit_id in aliases:
        pattern = re.compile(rf"\b{re.escape(alias.lower())}\b")
        for match in pattern.finditer(lowered):
            if any(occupied[match.start() : match.end()]):
                continue
            for index in range(match.start(), match.end()):
                occupied[index] = True
            found.append((match.start(), unit_id))
    found.sort()
    seen: list[str] = []
    for _, unit_id in found:
        if unit_id not in seen:
            seen.append(unit_id)
    return seen


def _enemy_threats(enemy: Army | None, catalog: Catalog) -> set[str]:
    threats: set[str] = set()
    if enemy is None:
        return threats
    for entry in enemy.units:
        if entry.quantity <= 0:
            continue
        unit = catalog.unit(entry.unit_id)
        if unit is None:
            continue
        if "cavalry" in unit.types:
            threats.add("cavalry")
        if "monster" in unit.types:
            threats.add("monster")
    return threats


def _is_front(unit_id: str, catalog: Catalog) -> bool:
    unit = catalog.unit(unit_id)
    return bool(unit and unit.line == 1 and not unit.is_mage and "artillery" not in unit.types)


def _is_rear(unit_id: str, catalog: Catalog) -> bool:
    unit = catalog.unit(unit_id)
    return bool(unit and unit.line >= 2 and not unit.is_mage)


def _needs_front(quantities: dict[str, int], catalog: Catalog) -> bool:
    has_front = False
    has_rear = False
    for unit_id, quantity in quantities.items():
        if quantity <= 0:
            continue
        unit = catalog.unit(unit_id)
        if unit is None or unit.is_mage:
            continue
        if unit.line == 1:
            has_front = True
        elif unit.line >= 2:
            has_rear = True
    return has_rear and not has_front


def _roles_of(unit_ids: set[str], catalog: Catalog) -> set[str]:
    roles: set[str] = set()
    for unit_id in unit_ids:
        unit = catalog.unit(unit_id)
        if unit is not None:
            roles.update(_unit_roles(unit))
    return roles


def _unit_roles(unit: UnitDef) -> set[str]:
    roles: set[str] = set()
    if unit.is_mage:
        roles.add("mage")
    if "artillery" in unit.types:
        roles.add("artillery")
    if "ranged_infantry" in unit.types:
        roles.add("ranged")
    if "cavalry" in unit.types:
        roles.add("cavalry")
    if "monster" in unit.types:
        roles.add("monster")
    if "flying" in unit.types:
        roles.add("flying")
    if "spear_infantry" in unit.types:
        roles.add("spear")
    if unit.line == 1 and not unit.is_mage and "artillery" not in unit.types:
        roles.add("front")
    return roles


def _has_mage(quantities: dict[str, int], catalog: Catalog) -> bool:
    return any(quantity > 0 and _is_mage(unit_id, catalog) for unit_id, quantity in quantities.items())


def _is_mage(unit_id: str, catalog: Catalog) -> bool:
    unit = catalog.unit(unit_id)
    return bool(unit and unit.is_mage)


def _price(unit_id: str, catalog: Catalog) -> int:
    unit = catalog.unit(unit_id)
    return unit.cost if unit is not None else 0


def _cost(quantities: dict[str, int], catalog: Catalog) -> int:
    return sum(_price(unit_id, catalog) * quantity for unit_id, quantity in quantities.items() if quantity > 0)


def _set_cost(unit_ids: list[str], catalog: Catalog) -> int:
    return sum(_price(unit_id, catalog) for unit_id in unit_ids)

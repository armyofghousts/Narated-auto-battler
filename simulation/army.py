"""Army cost and validation. Manual and generated armies use the same rules."""

from __future__ import annotations

from pydantic import ValidationError

from models.army import Army, ArmyUnit
from simulation.catalog import Catalog, get_catalog


class ArmyValidationError(Exception):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


def _quantity_error(message: str) -> str:
    text = message.lower()
    if "negative" in text:
        return "Quantity cannot be negative."
    if "integer" in text or "int" in text:
        return "Quantity must be an integer."
    return message


def interpret_army(data: object, *, budget: int, name: str = "Army") -> tuple[Army | None, list[str]]:
    """Parse an army payload and return semantic errors. The army is None when parsing fails."""
    if not isinstance(data, dict):
        return None, ["Army data must be an object."]
    if isinstance(budget, bool) or not isinstance(budget, int) or budget < 1:
        return None, ["The points budget must be a positive integer."]
    payload = {
        "faction": data.get("faction"),
        "units": data.get("units", []),
        "spellId": data.get("spellId", data.get("spell_id")),
        "budget": budget,
        "name": name,
    }
    try:
        army = Army.model_validate(payload)
    except ValidationError as exc:
        return None, _format_parse_errors(exc)
    errors = validation_errors(army)
    if errors:
        return army, errors
    return army, []


def _format_parse_errors(exc: ValidationError) -> list[str]:
    messages: list[str] = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error["loc"])
        message = error["msg"]
        if "quantity" in location:
            messages.append(f"{location}: {_quantity_error(message)}")
        elif location:
            messages.append(f"{location}: {message}")
        else:
            messages.append(message)
    return messages or ["The army could not be read."]


def validation_errors(army: Army, catalog: Catalog | None = None) -> list[str]:
    catalog = catalog or get_catalog()
    errors: list[str] = []
    if army.faction not in catalog.factions:
        names = ", ".join(catalog.factions)
        errors.append(f"Unknown faction '{army.faction}'. Valid factions: {names}.")

    seen: set[str] = set()
    mage_count = 0
    positive = 0
    for entry in army.units:
        if entry.quantity == 0:
            continue
        positive += 1
        if entry.unit_id in seen:
            errors.append(
                f"Duplicate unit '{entry.unit_id}'. Combine the quantities into one entry."
            )
            continue
        seen.add(entry.unit_id)
        unit = catalog.unit(entry.unit_id)
        if unit is None:
            errors.append(f"Unknown unit id '{entry.unit_id}'.")
            continue
        if unit.faction != army.faction:
            errors.append(f"{unit.name} belongs to {unit.faction}, not {army.faction}.")
        if unit.is_mage:
            mage_count += entry.quantity

    if positive == 0:
        errors.append("An army must contain at least one unit.")
    if mage_count > 1:
        errors.append("An army can contain at most one mage.")

    if army.spell_id:
        if mage_count == 0:
            errors.append("A spell cannot be used without a mage.")
        spell = catalog.spell(army.spell_id)
        if spell is None:
            errors.append(f"Unknown spell id '{army.spell_id}'.")
        elif spell.faction != army.faction:
            errors.append(f"{spell.name} belongs to {spell.faction}, not {army.faction}.")

    total = army_point_cost(army, catalog)
    if total > army.budget:
        errors.append(f"Army cost {total} exceeds the budget of {army.budget}.")
    return errors


def army_point_cost(army: Army, catalog: Catalog | None = None) -> int:
    catalog = catalog or get_catalog()
    total = 0
    for entry in army.units:
        if entry.quantity <= 0:
            continue
        unit = catalog.unit(entry.unit_id)
        if unit is None:
            continue
        total += unit.cost * entry.quantity
    return total


def calculate_army_cost(army: Army, catalog: Catalog | None = None) -> dict:
    catalog = catalog or get_catalog()
    errors: list[str] = []
    total = 0
    for entry in army.units:
        if entry.quantity <= 0:
            continue
        unit = catalog.unit(entry.unit_id)
        if unit is None:
            errors.append(f"Unknown unit id '{entry.unit_id}'.")
            continue
        total += unit.cost * entry.quantity
    return {
        "totalPoints": total,
        "maximumBudget": army.budget,
        "remainingPoints": army.budget - total,
        "budgetExceeded": total > army.budget,
        "errors": errors,
    }


def require_valid(army: Army, catalog: Catalog | None = None) -> None:
    errors = validation_errors(army, catalog)
    if errors:
        raise ArmyValidationError(errors)


def positive_units(army: Army) -> list[ArmyUnit]:
    return [entry for entry in army.units if entry.quantity > 0]

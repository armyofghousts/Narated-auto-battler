"""The six callable agent tools. Combat results come from the Python simulator."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from agent.context import AgentContext, SimulationCandidate
from models.army import Army, ArmyUnit
from serialization import to_public
from simulation.army import army_point_cost, calculate_army_cost, interpret_army
from simulation.battle import simulate_battle
from simulation.catalog import get_catalog
from simulation.precision import D

_UNIT = {
    "type": "object",
    "properties": {
        "unitId": {"type": "string"},
        "quantity": {"type": "integer"},
    },
    "required": ["unitId", "quantity"],
}
_ARMY = {
    "type": "object",
    "properties": {
        "faction": {"type": "string"},
        "units": {"type": "array", "items": _UNIT},
        "spellId": {"type": ["string", "null"]},
    },
    "required": ["faction", "units"],
}


class EmptyInput(BaseModel):
    model_config = ConfigDict(extra="ignore")


class FactionInput(BaseModel):
    faction: str


class ArmyToolInput(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    faction: str
    units: list[ArmyUnit]
    spell_id: str | None = Field(default=None, alias="spellId")

    @field_validator("spell_id", mode="before")
    @classmethod
    def blank_spell(cls, value: object) -> object:
        if value == "":
            return None
        return value


class SimulateInput(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    army_a: ArmyToolInput = Field(alias="armyA")
    army_b: ArmyToolInput = Field(alias="armyB")


def tool_specs() -> list[dict]:
    faction_param = {
        "type": "string",
        "description": "The Empire, High Elves, Warriors of Chaos, or Greenskins.",
    }
    return [
        _spec(
            "get_units",
            "List the units of one faction, including ids, cost, statistics, traits, and battle line.",
            {"faction": faction_param},
            ["faction"],
        ),
        _spec(
            "get_spells",
            "List the three spells of one faction and what each spell does.",
            {"faction": faction_param},
            ["faction"],
        ),
        _spec(
            "get_combat_modifiers",
            "Return the damage formula, targeting rules, trait modifiers, and special-ability notes.",
            {},
            [],
        ),
        _spec(
            "calculate_army_cost",
            "Calculate the point cost of an army. The budget is the one fixed for this task.",
            {"faction": faction_param, "units": {"type": "array", "items": _UNIT}, "spellId": {"type": ["string", "null"]}},
            ["faction", "units"],
        ),
        _spec(
            "validate_army",
            "Validate faction, unit ids, quantities, budget, the one-mage limit, and spell selection.",
            {"faction": faction_param, "units": {"type": "array", "items": _UNIT}, "spellId": {"type": ["string", "null"]}},
            ["faction", "units"],
        ),
        _spec(
            "simulate_battle",
            "Simulate a deterministic battle between Army A and Army B. The result is calculated in Python, not by the model.",
            {"armyA": _ARMY, "armyB": _ARMY},
            ["armyA", "armyB"],
        ),
    ]


def _spec(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


def execute_tool(name: str, arguments: object, context: AgentContext) -> dict:
    handler = _HANDLERS.get(name)
    if handler is None:
        return {"ok": False, "error": f"Unknown tool '{name}'."}
    model, function = handler
    try:
        payload = _coerce_arguments(arguments)
        parsed = model.model_validate(payload)
    except ValidationError as exc:
        return {
            "ok": False,
            "error": "Invalid arguments.",
            "details": [f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in exc.errors()],
        }
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    try:
        return function(parsed, context)
    except Exception as exc:
        return {"ok": False, "error": f"Tool execution failed: {exc}"}


def _coerce_arguments(arguments: object) -> dict:
    if arguments is None:
        return {}
    if isinstance(arguments, str):
        import json

        text = arguments.strip()
        if not text:
            return {}
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError("Tool arguments are not valid JSON.") from exc
        if not isinstance(parsed, dict):
            raise ValueError("Tool arguments must be a JSON object.")
        return parsed
    if isinstance(arguments, dict):
        return arguments
    raise ValueError("Tool arguments must be an object.")


def _get_units(data: FactionInput, context: AgentContext) -> dict:
    del context
    catalog = get_catalog()
    if data.faction not in catalog.factions:
        return {"ok": False, "error": f"Unknown faction '{data.faction}'.", "validFactions": catalog.factions}
    units = [
        {
            "unitId": unit.id,
            "name": unit.name,
            "cost": unit.cost,
            "attack": unit.attack,
            "defense": unit.defense,
            "health": unit.health,
            "line": unit.line,
            "types": unit.types,
        }
        for unit in catalog.units_for(data.faction)
    ]
    return {"ok": True, "faction": data.faction, "units": units}


def _get_spells(data: FactionInput, context: AgentContext) -> dict:
    catalog = get_catalog()
    if data.faction not in catalog.factions:
        return {"ok": False, "error": f"Unknown faction '{data.faction}'.", "validFactions": catalog.factions}
    if context.faction is None or data.faction == context.faction:
        context.spells_loaded = True
    spells = [
        {
            "id": spell.id,
            "name": spell.name,
            "faction": spell.faction,
            "description": spell.description,
            "effect": to_public(spell.effect),
        }
        for spell in catalog.spells_for(data.faction)
    ]
    return {"ok": True, "faction": data.faction, "spells": spells}


def _get_modifiers(data: EmptyInput, context: AgentContext) -> dict:
    del data
    context.modifiers_loaded = True
    return {"ok": True, "combatModifiers": to_public(get_catalog().modifiers)}


def _calculate(data: ArmyToolInput, context: AgentContext) -> dict:
    army, errors = _as_army(data, context.budget, "Army")
    if army is None:
        return {"ok": False, "error": "The army could not be read.", "details": errors}
    cost = calculate_army_cost(army)
    cost["ok"] = not cost["errors"]
    if errors:
        cost["errors"] = errors + cost["errors"]
        cost["ok"] = False
    return cost


def _validate(data: ArmyToolInput, context: AgentContext) -> dict:
    army, errors = _as_army(data, context.budget, "Army")
    if army is None:
        return {"ok": False, "valid": False, "errors": errors}
    if context.faction and army.faction != context.faction:
        errors = [f"The faction must stay {context.faction}."] + errors
    total = army_point_cost(army)
    return {
        "ok": not errors,
        "valid": not errors,
        "errors": errors,
        "totalPoints": total,
        "maximumBudget": context.budget,
        "remainingPoints": context.budget - total,
        "budgetExceeded": total > context.budget,
    }


def _simulate(data: SimulateInput, context: AgentContext) -> dict:
    if context.mode == "builder" and not context.allow_enemy:
        return {"ok": False, "error": "Enemy composition access was not permitted."}
    army_a, errors_a = _as_army(data.army_a, context.budget, "Army A")
    army_b, errors_b = _as_army(data.army_b, context.budget, "Army B")
    if army_a is None or army_b is None or errors_a or errors_b:
        return {"ok": False, "error": "One or both armies are invalid.", "details": errors_a + errors_b}
    if context.faction and army_a.faction != context.faction:
        return {"ok": False, "error": f"Army A must stay {context.faction}."}
    if context.mode in ("builder", "optimizer"):
        if context.enemy is None:
            return {"ok": False, "error": "No enemy army is available for simulation."}
        if not _same_army(army_b, context.enemy):
            return {"ok": False, "error": "Army B is fixed. Pass the enemy army unchanged."}
    if context.mode == "optimizer":
        prepared, prepare_error = _prepare_optimizer_army(army_a, context)
        if prepare_error is not None:
            return prepare_error
        army_a = prepared
    result = simulate_battle(army_a, army_b)
    if context.mode == "optimizer":
        context.simulated_signatures.add(_composition_signature(army_a))
        context.simulation_count += 1
        context.candidates.append(
            SimulationCandidate(army=army_a.model_copy(deep=True), result=result, index=context.simulation_count)
        )
    return {"ok": True, "simulation": _battle_summary(result)}


def _as_army(data: ArmyToolInput, budget: int, name: str) -> tuple[Army | None, list[str]]:
    payload = {
        "faction": data.faction,
        "units": [{"unitId": unit.unit_id, "quantity": unit.quantity} for unit in data.units],
        "spellId": data.spell_id,
    }
    return interpret_army(payload, budget=budget, name=name)


def _prepare_optimizer_army(army: Army, context: AgentContext) -> tuple[Army, dict | None]:
    """Keep the first simulation identical to the current army. Fit later revisions to the budget."""
    if context.simulation_count == 0:
        if context.baseline_army is not None and not _same_army(army, context.baseline_army):
            return army, {
                "ok": False,
                "error": (
                    "The first simulation must use the current Army A unchanged. "
                    "Pass that army as Army A, then revise it after reading the result."
                ),
            }
        return army, None

    if _composition_signature(army) in context.simulated_signatures:
        return army, {
            "ok": False,
            "error": (
                "This Army A composition was already simulated. "
                "Change the units, quantities, or spell before simulating again."
            ),
        }
    fitted, errors = _fit_revision(army, context)
    if fitted is None:
        return army, {"ok": False, "error": "The revised army could not be fitted to the budget.", "details": errors}
    signature = _composition_signature(fitted)
    if signature in context.simulated_signatures or _too_similar(fitted, context.candidates, context.budget):
        return fitted, {
            "ok": False,
            "error": (
                "This Army A composition was already simulated or is too close to one. "
                "Change the unit types, spell, or quantities by a meaningful amount."
            ),
        }
    if context.max_simulations is not None and context.simulation_count >= context.max_simulations:
        return fitted, {
            "ok": False,
            "error": (
                f"Maximum of {context.max_simulations} optimization simulations reached. "
                "Choose an army from the results you already have."
            ),
        }
    return fitted, None


def _fit_revision(army: Army, context: AgentContext) -> tuple[Army | None, list[str]]:
    from agent.budget_fit import fit_proposal
    from models.agent import ArmyBuildOutput
    from models.army import ArmyUnit

    proposal = ArmyBuildOutput.model_validate(
        {
            "faction": army.faction,
            "units": [
                {"unitId": unit.unit_id, "quantity": unit.quantity}
                for unit in army.units
                if unit.quantity > 0
            ],
            "spellId": army.spell_id,
            "totalPoints": army_point_cost(army),
            "strategy": context.user_strategy.strip() or "A revised army.",
        }
    )
    fitted = fit_proposal(
        proposal,
        budget=context.budget,
        faction=army.faction,
        user_strategy=context.user_strategy,
        enemy=context.enemy,
    )
    if fitted.army is None:
        return None, fitted.errors
    revised = Army(
        faction=fitted.army.faction,
        units=[
            ArmyUnit(unit_id=unit.unit_id, quantity=unit.quantity)
            for unit in fitted.army.units
            if unit.quantity > 0
        ],
        spell_id=fitted.army.spell_id,
        budget=context.budget,
        name="Army A",
    )
    return revised, []


def _too_similar(candidate: Army, previous: list, budget: int) -> bool:
    candidate_units = {unit.unit_id: unit.quantity for unit in candidate.units if unit.quantity > 0}
    candidate_cost = army_point_cost(candidate)
    for prior in previous:
        prior_units = {unit.unit_id: unit.quantity for unit in prior.army.units if unit.quantity > 0}
        if set(candidate_units) != set(prior_units) or candidate.spell_id != prior.army.spell_id:
            continue
        quantity_delta = sum(abs(candidate_units[unit_id] - prior_units[unit_id]) for unit_id in candidate_units)
        cost_delta = abs(candidate_cost - army_point_cost(prior.army))
        if quantity_delta <= 1 or cost_delta < max(10, budget // 20):
            return True
    return False


def _composition_signature(army: Army) -> tuple:
    units = tuple(sorted((unit.unit_id, unit.quantity) for unit in army.units if unit.quantity > 0))
    return (army.faction, army.spell_id, units)


def _same_army(left: Army, right: Army) -> bool:
    def signature(army: Army) -> tuple:
        units = tuple(sorted((unit.unit_id, unit.quantity) for unit in army.units if unit.quantity > 0))
        return (army.faction, army.spell_id, units)

    return signature(left) == signature(right)


def _battle_summary(result) -> dict:
    return {
        "winner": result.winner,
        "status": result.status,
        "victoryClassification": result.victory_classification,
        "rounds": result.rounds,
        "terminationReason": result.termination_reason,
        "armyA": _side_summary(result.army_a),
        "armyB": _side_summary(result.army_b),
        "notableEvents": [
            {"round": event.round_number, "type": event.type, "message": event.message}
            for event in result.events
            if event.type != "battle_started"
        ][:30],
    }


def _side_summary(summary) -> dict:
    loss = D(0)
    if summary.initial_points:
        loss = (D(summary.initial_points - summary.surviving_original_points) / D(summary.initial_points)) * D(100)
    return {
        "faction": summary.faction,
        "initialPoints": summary.initial_points,
        "survivingOriginalPoints": summary.surviving_original_points,
        "survivingValuePercentage": to_public(summary.surviving_value_percentage),
        "enemyLossPercentage": to_public(loss),
        "units": [
            {
                "unitId": unit.unit_id,
                "name": unit.name,
                "initialCount": unit.initial_count,
                "survivingCount": unit.surviving_count,
                "casualties": unit.casualties,
            }
            for unit in summary.units
        ],
    }


_HANDLERS = {
    "get_units": (FactionInput, _get_units),
    "get_spells": (FactionInput, _get_spells),
    "get_combat_modifiers": (EmptyInput, _get_modifiers),
    "calculate_army_cost": (ArmyToolInput, _calculate),
    "validate_army": (ArmyToolInput, _validate),
    "simulate_battle": (SimulateInput, _simulate),
}

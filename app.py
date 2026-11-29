"""Flask application for army building, optimization, and battle simulation."""

from __future__ import annotations

import json
import os

from flask import Flask, Response, request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agent.builder import generate_army
from agent.client import OllamaUnavailableError
from agent.loop import AgentRunError
from agent.narrator import deterministic_narration, narrate
from agent.optimizer import optimize_army
from models.army import Army, ArmyUnit
from models.battle import BattleResult
from serialization import to_public
from simulation.army import army_point_cost, calculate_army_cost, interpret_army
from simulation.battle import simulate_battle
from simulation.catalog import get_catalog

MAX_BUDGET = 1_000_000


class ArmyPayload(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    faction: str
    units: list[ArmyUnit]
    spell_id: str | None = Field(default=None, alias="spellId")
    name: str = "Army"


class GeneratePayload(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    faction: str
    budget: int = Field(gt=0, le=MAX_BUDGET)
    strategy: str = Field(default="", max_length=2000)
    allow_enemy_info: bool = Field(default=False, alias="allowEnemyInfo")
    enemy: ArmyPayload | None = None


class OptimizePayload(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    budget: int = Field(gt=0, le=MAX_BUDGET)
    strategy: str = Field(default="", max_length=2000)
    allow_enemy_info: bool = Field(default=False, alias="allowEnemyInfo")
    army: ArmyPayload
    enemy: ArmyPayload


class SimulatePayload(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    budget: int = Field(gt=0, le=MAX_BUDGET)
    army_a: ArmyPayload = Field(alias="armyA")
    army_b: ArmyPayload = Field(alias="armyB")


class NarratePayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    result: BattleResult


def create_app() -> Flask:
    app = Flask(__name__)

    @app.get("/")
    def setup_page():
        return _page("army_builder.html")

    @app.get("/army-builder")
    def army_builder_page():
        return _page("army_builder.html")

    @app.get("/battle")
    def battle_page():
        return _page("battle_results.html")

    @app.get("/api/factions")
    def factions():
        return json_response({"factions": get_catalog().factions})

    @app.get("/api/units")
    def units():
        faction = request.args.get("faction", "").strip()
        catalog = get_catalog()
        if not faction:
            return json_error("A faction is required.", 400)
        if faction not in catalog.factions:
            return json_error(f"Unknown faction '{faction}'.", 404)
        payload = []
        for unit in catalog.units_for(faction):
            payload.append(
                {
                    "id": unit.id,
                    "name": unit.name,
                    "faction": unit.faction,
                    "types": unit.types,
                    "cost": unit.cost,
                    "attack": unit.attack,
                    "defense": unit.defense,
                    "health": unit.health,
                    "line": unit.line,
                    "image": unit.image,
                    "mage": unit.is_mage,
                }
            )
        return json_response({"faction": faction, "units": payload})

    @app.get("/api/spells")
    def spells():
        faction = request.args.get("faction", "").strip()
        catalog = get_catalog()
        if not faction:
            return json_error("A faction is required.", 400)
        if faction not in catalog.factions:
            return json_error(f"Unknown faction '{faction}'.", 404)
        return json_response({"faction": faction, "spells": catalog.spells_for(faction)})

    @app.get("/api/combat-modifiers")
    def combat_modifiers():
        return json_response(get_catalog().modifiers)

    @app.post("/api/army/cost")
    def army_cost():
        payload, error = _parse(ArmyPayload)
        if error:
            return error
        budget, error = _budget_from_body()
        if error:
            return error
        army, errors = _load_army(payload, budget, payload.name)
        if army is None:
            return json_error("The army could not be read.", 422, errors)
        cost = calculate_army_cost(army)
        cost["errors"] = errors + cost["errors"]
        cost["valid"] = not cost["errors"]
        return json_response(cost)

    @app.post("/api/army/validate")
    def army_validate():
        payload, error = _parse(ArmyPayload)
        if error:
            return error
        budget, error = _budget_from_body()
        if error:
            return error
        army, errors = _load_army(payload, budget, payload.name)
        if army is None:
            return json_error("The army could not be read.", 422, errors)
        total = army_point_cost(army)
        return json_response(
            {
                "valid": not errors,
                "errors": errors,
                "totalPoints": total,
                "maximumBudget": budget,
                "remainingPoints": budget - total,
                "budgetExceeded": total > budget,
            }
        )

    @app.post("/api/army/generate")
    def army_generate():
        payload, error = _parse(GeneratePayload)
        if error:
            return error
        if payload.faction not in get_catalog().factions:
            return json_error(f"Unknown faction '{payload.faction}'.", 422)
        enemy = None
        if payload.allow_enemy_info:
            if payload.enemy is None:
                return json_error("Enemy access was permitted, but no enemy army was provided.", 422)
            enemy, errors = _load_army(payload.enemy, payload.budget, "Enemy")
            if enemy is None or errors:
                return json_error("The enemy army is invalid.", 422, errors)
        try:
            output, trace = generate_army(
                faction=payload.faction,
                budget=payload.budget,
                strategy=payload.strategy,
                enemy=enemy,
                allow_enemy=payload.allow_enemy_info,
            )
        except OllamaUnavailableError as exc:
            return json_error(str(exc), 503)
        except AgentRunError as exc:
            status = 503 if exc.trace.termination_reason == "ollama_unavailable" else 422
            return json_error(str(exc), status, extra={"terminationReason": exc.trace.termination_reason, "trace": exc.trace})
        return json_response({"army": output, "trace": trace})

    @app.post("/api/army/optimize")
    def army_optimize():
        payload, error = _parse(OptimizePayload)
        if error:
            return error
        if not payload.allow_enemy_info:
            return json_error("Optimization requires permission to view the enemy army.", 403)
        friendly, friendly_errors = _load_army(payload.army, payload.budget, "Army")
        enemy, enemy_errors = _load_army(payload.enemy, payload.budget, "Enemy")
        if friendly is None or enemy is None or friendly_errors or enemy_errors:
            return json_error("Both armies must be valid before optimization.", 422, friendly_errors + enemy_errors)
        try:
            result = optimize_army(
                army=friendly,
                enemy=enemy,
                budget=payload.budget,
                strategy=payload.strategy,
            )
        except OllamaUnavailableError as exc:
            return json_error(str(exc), 503)
        except AgentRunError as exc:
            status = 503 if exc.trace.termination_reason == "ollama_unavailable" else 422
            return json_error(str(exc), status, extra={"terminationReason": exc.trace.termination_reason, "trace": exc.trace})
        return json_response(result)

    @app.post("/api/battle/simulate")
    def battle_simulate():
        payload, error = _parse(SimulatePayload)
        if error:
            return error
        army_a, errors_a = _load_army(payload.army_a, payload.budget, "Army A")
        army_b, errors_b = _load_army(payload.army_b, payload.budget, "Army B")
        if army_a is None or army_b is None or errors_a or errors_b:
            return json_error("One or both armies are invalid.", 422, errors_a + errors_b)
        result = simulate_battle(army_a, army_b)
        body = to_public(result)
        narration = deterministic_narration(result)
        body["deterministicSummary"] = narration.summary
        body["deterministicAssessment"] = narration.tactical_assessment
        return json_response(body)

    @app.post("/api/battle/narrate")
    def battle_narrate():
        payload, error = _parse(NarratePayload)
        if error:
            return error
        try:
            narration = narrate(payload.result)
        except Exception:
            narration = deterministic_narration(payload.result)
        return json_response(narration)

    return app


def _page(name: str) -> Response:
    from flask import render_template

    return render_template(name)


def _parse(model: type[BaseModel]):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None, json_error("Request body must be a JSON object.", 400)
    try:
        return model.model_validate(data), None
    except ValidationError as exc:
        return None, json_error("Invalid request.", 422, _format_errors(exc))


def _budget_from_body():
    data = request.get_json(silent=True) or {}
    budget = data.get("budget")
    if isinstance(budget, bool) or not isinstance(budget, int) or isinstance(budget, bool):
        return None, json_error("The points budget must be a positive integer.", 422)
    if budget < 1 or budget > MAX_BUDGET:
        return None, json_error(f"The points budget must be from 1 to {MAX_BUDGET}.", 422)
    return budget, None


def _load_army(payload: ArmyPayload, budget: int, name: str) -> tuple[Army | None, list[str]]:
    army, errors = interpret_army(payload.model_dump(by_alias=True), budget=budget, name=name or payload.name)
    label = name or payload.name
    return army, [f"{label}: {error}" for error in errors]


def _format_errors(exc: ValidationError) -> list[str]:
    messages = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error["loc"])
        messages.append(f"{location}: {error['msg']}" if location else error["msg"])
    return messages


def json_response(payload, status: int = 200) -> Response:
    return Response(json.dumps(to_public(payload)), status=status, mimetype="application/json")


def json_error(message: str, status: int, details: list[str] | None = None, extra: dict | None = None) -> Response:
    body = {"error": message}
    if details:
        body["details"] = details
    if extra:
        body.update(extra)
    return json_response(body, status)


app = create_app()


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True)

"""AI army builder. The model chooses which tools to call."""

from __future__ import annotations

import json

from agent.client import OllamaClient
from agent.context import AgentContext
from agent.loop import run_agent
from agent.prompts import BUILDER_SYSTEM
from models.agent import ArmyBuildOutput
from models.army import Army
from serialization import to_public
from simulation.army import army_point_cost, interpret_army


def generate_army(
    *,
    faction: str,
    budget: int,
    strategy: str = "",
    enemy: Army | None = None,
    allow_enemy: bool = False,
    client: OllamaClient | None = None,
    max_steps: int | None = None,
) -> tuple[ArmyBuildOutput, object]:
    context = AgentContext(
        mode="builder",
        budget=budget,
        faction=faction,
        enemy=enemy if allow_enemy else None,
        allow_enemy=allow_enemy and enemy is not None,
    )
    user = _user_prompt(faction, budget, strategy, enemy if context.allow_enemy else None)

    def validate(output: ArmyBuildOutput) -> list[str]:
        return _validate_built_army(output, faction, budget)

    return run_agent(
        task="army_builder",
        system_prompt=BUILDER_SYSTEM,
        user_prompt=user,
        output_model=ArmyBuildOutput,
        context=context,
        validate_output=validate,
        trace_input={
            "faction": faction,
            "budget": budget,
            "strategy": strategy,
            "allowEnemyInfo": context.allow_enemy,
            "enemy": _army_input(enemy) if context.allow_enemy and enemy is not None else None,
        },
        client=client,
        max_steps=max_steps,
    )


def _validate_built_army(output: ArmyBuildOutput, faction: str, budget: int) -> list[str]:
    errors: list[str] = []
    if output.faction != faction:
        errors.append(f"The faction must stay {faction}.")
    army, semantic = interpret_army(
        {
            "faction": output.faction,
            "units": [{"unitId": unit.unit_id, "quantity": unit.quantity} for unit in output.units],
            "spellId": output.spell_id,
        },
        budget=budget,
    )
    errors.extend(semantic)
    if army is not None and not semantic and not errors:
        cost = army_point_cost(army)
        if output.total_points != cost:
            errors.append(f"totalPoints is {output.total_points}, but the army costs {cost}.")
    return errors


def _user_prompt(faction: str, budget: int, strategy: str, enemy: Army | None) -> str:
    lines = [
        f"Faction: {faction}",
        f"Maximum points: {budget}",
        f"Strategy instructions: {strategy.strip() or 'Build a balanced legal army.'}",
    ]
    if enemy is None:
        lines.append("Enemy army: not available. Do not invent one and do not call simulate_battle.")
    else:
        lines.append("Enemy army (pass this unchanged as Army B if you simulate):")
        lines.append(json.dumps(to_public(_army_input(enemy))))
    return "\n".join(lines)


def _army_input(army: Army) -> dict:
    return {
        "faction": army.faction,
        "units": [
            {"unitId": unit.unit_id, "quantity": unit.quantity}
            for unit in army.units
            if unit.quantity > 0
        ],
        "spellId": army.spell_id,
    }

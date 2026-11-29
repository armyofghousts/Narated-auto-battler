"""AI army builder. The model chooses which tools to call."""

from __future__ import annotations

import json

from agent.budget_fit import fit_proposal, minimum_spend, proposal_signature
from agent.client import OllamaClient
from agent.context import AgentContext
from agent.loop import AgentRunError, run_agent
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
        signature = proposal_signature(output)
        if signature in context.rejected_signatures:
            recovered = _recover(context)
            if recovered is not None:
                _copy_army(output, recovered)
                return []
            return [
                "This composition was already rejected. Change the unit selection or spell before submitting it again."
            ]
        fitted = fit_proposal(
            output,
            budget=budget,
            faction=faction,
            user_strategy=strategy,
            enemy=context.enemy,
        )
        if fitted.errors:
            context.rejected_signatures.add(signature)
            return fitted.errors
        assert fitted.army is not None
        _remember(context, fitted.army)
        if not context.modifiers_loaded:
            return ["Call get_combat_modifiers and use those rules before returning the army."]
        if fitted.army.spell_id and not context.spells_loaded:
            return ["Call get_spells for this faction before selecting a spell."]
        _copy_army(output, fitted.army)
        return []

    try:
        output, trace = run_agent(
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
    except AgentRunError as exc:
        trace = exc.trace
        recovered = _recover(context)
        if trace.termination_reason != "max_steps" or recovered is None:
            raise
        trace.final_output = to_public(recovered)
        return recovered, trace
    return output, trace


def _remember(context: AgentContext, army: ArmyBuildOutput) -> None:
    context.proposal_index += 1
    key = (
        army.total_points >= minimum_spend(context.budget),
        context.modifiers_loaded,
        army.total_points,
        context.proposal_index,
    )
    if context.best_army is None or key > context.best_key:
        context.best_army = army.model_copy(deep=True)
        context.best_key = key


def _recover(context: AgentContext) -> ArmyBuildOutput | None:
    if context.best_army is None or not context.modifiers_loaded:
        return None
    army = context.best_army.model_copy(deep=True)
    if army.spell_id and not context.spells_loaded:
        army.spell_id = None
        army.strategy = _strategy_without_spell(army, context.budget)
    return army


def _strategy_without_spell(army: ArmyBuildOutput, budget: int) -> str:
    from agent.budget_fit import describe_army

    units = [(unit.unit_id, unit.quantity) for unit in army.units if unit.quantity > 0]
    return describe_army(
        faction=army.faction,
        units=units,
        spell_id=None,
        budget=budget,
        cost=army.total_points,
    )


def _copy_army(target: ArmyBuildOutput, source: ArmyBuildOutput) -> None:
    target.faction = source.faction
    target.units = [unit.model_copy() for unit in source.units]
    target.spell_id = source.spell_id
    target.total_points = source.total_points
    target.strategy = source.strategy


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
        f"Strategy instructions: {strategy.strip() or 'Choose an effective army for this faction.'}",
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

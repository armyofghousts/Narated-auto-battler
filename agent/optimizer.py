"""Army optimizer. Python ranks every simulated candidate."""

from __future__ import annotations

import json
from decimal import Decimal

from agent.budget_fit import describe_army, fit_proposal, parse_restrictions, strategy_matches_army
from agent.builder import _army_input, _validate_built_army
from agent.client import OllamaClient
from agent.context import AgentContext, SimulationCandidate
from agent.loop import AgentRunError, run_agent
from agent.prompts import optimizer_prompt
from models.agent import ArmyBuildOutput, AgentTrace
from models.army import Army
from serialization import to_public
from simulation.army import army_point_cost
from simulation.precision import D


def optimize_army(
    *,
    army: Army,
    enemy: Army,
    budget: int,
    strategy: str = "",
    client: OllamaClient | None = None,
    max_steps: int | None = None,
    max_simulations: int | None = None,
) -> dict:
    from config import get_settings

    limit = max_simulations if max_simulations is not None else get_settings().max_optimization_simulations
    context = AgentContext(
        mode="optimizer",
        budget=budget,
        faction=army.faction,
        enemy=enemy,
        allow_enemy=True,
        baseline_army=army,
        user_strategy=strategy,
        max_simulations=limit,
    )
    user = "\n".join(
        [
            f"Faction: {army.faction}",
            f"Maximum points: {budget}",
            f"Strategy instructions: {strategy.strip() or 'Improve this army against the enemy.'}",
            "Current Army A:",
            json.dumps(to_public(_army_input(army))),
            "Fixed Army B:",
            json.dumps(to_public(_army_input(enemy))),
        ]
    )

    def validate(output: ArmyBuildOutput) -> list[str]:
        required = _required_simulations(context)
        if context.simulation_count < required:
            return [
                (
                    f"Complete {required} simulations before the final answer. "
                    f"Completed simulations: {context.simulation_count}. "
                    "The first simulation is the current Army A. "
                    "Each later simulation must be a meaningfully different composition based on the battle results. "
                    "A Decisive Victory does not end the search while simulations remain."
                )
            ]
        return _validate_built_army(output, army.faction, budget)

    output: ArmyBuildOutput | None = None
    try:
        output, trace = run_agent(
            task="army_optimizer",
            system_prompt=optimizer_prompt(limit),
            user_prompt=user,
            output_model=ArmyBuildOutput,
            context=context,
            validate_output=validate,
            trace_input={
                "budget": budget,
                "strategy": strategy,
                "army": _army_input(army),
                "enemy": _army_input(enemy),
                "maxSimulations": limit,
            },
            client=client,
            max_steps=max_steps,
        )
    except AgentRunError as exc:
        trace = exc.trace
        if trace.termination_reason != "max_steps" or not context.candidates:
            raise
        output = None

    if not context.candidates:
        trace.termination_reason = trace.termination_reason or "max_steps"
        raise AgentRunError("The optimizer finished without a simulated candidate.", trace)

    ranked = sorted(context.candidates, key=_rank_key, reverse=True)
    best = ranked[0]
    explanation = _explanation(output, best, trace, budget)
    trace.simulation_count = context.simulation_count
    trace.final_output = to_public(_public_army(best.army, explanation))
    return {
        "army": _public_army(best.army, explanation),
        "simulationsPerformed": context.simulation_count,
        "candidates": [_candidate_view(candidate, best.index) for candidate in context.candidates],
        "selectedIndex": best.index,
        "explanation": explanation,
        "terminationReason": trace.termination_reason,
        "trace": trace,
    }


def _required_simulations(context: AgentContext) -> int:
    limit = context.max_simulations if context.max_simulations is not None else 1
    target = min(3, max(1, limit))
    if target == 1 or context.baseline_army is None:
        return 1
    if _has_alternative(context.baseline_army, context.budget, context.user_strategy):
        return target
    return 1


def _has_alternative(baseline: Army, budget: int, strategy: str) -> bool:
    """True when the roster and the user's restrictions allow another legal composition."""
    from simulation.catalog import get_catalog

    catalog = get_catalog()
    roster = catalog.units_for(baseline.faction)
    restrictions = parse_restrictions(strategy or "", roster)
    quantities = {unit.unit_id: unit.quantity for unit in baseline.units if unit.quantity > 0}
    baseline_key = (
        baseline.faction,
        baseline.spell_id,
        tuple(sorted(quantities.items())),
    )
    trials: list[dict[str, int]] = []
    for unit_id, quantity in quantities.items():
        spec = catalog.unit(unit_id)
        if spec is None or spec.is_mage:
            continue
        trial = dict(quantities)
        trial[unit_id] = quantity + 5
        trials.append(trial)
    for unit in roster:
        if unit.id in restrictions.forbidden:
            continue
        if restrictions.exclusive and unit.id not in restrictions.only:
            continue
        if unit.is_mage and any(
            (catalog.unit(unit_id).is_mage if catalog.unit(unit_id) else False) for unit_id in quantities
        ):
            continue
        trial = dict(quantities)
        trial[unit.id] = 1 if unit.is_mage else trial.get(unit.id, 0) + 1
        trials.append(trial)
    for trial in trials:
        proposal = ArmyBuildOutput.model_validate(
            {
                "faction": baseline.faction,
                "units": [{"unitId": unit_id, "quantity": quantity} for unit_id, quantity in trial.items()],
                "spellId": baseline.spell_id,
                "totalPoints": 1,
                "strategy": strategy.strip() or "An alternative army.",
            }
        )
        fitted = fit_proposal(
            proposal,
            budget=budget,
            faction=baseline.faction,
            user_strategy=strategy,
            enemy=None,
        )
        if fitted.army is None:
            continue
        key = (
            fitted.army.faction,
            fitted.army.spell_id,
            tuple(sorted((unit.unit_id, unit.quantity) for unit in fitted.army.units if unit.quantity > 0)),
        )
        if key != baseline_key:
            return True
    return False


def _rank_key(candidate: SimulationCandidate) -> tuple:
    """Higher is better. Wins outrank draws, draws outrank inconclusive results, and those outrank defeats."""
    result = candidate.result
    own = result.army_a.surviving_value_percentage
    enemy_loss = _loss_percentage(result.army_b.initial_points, result.army_b.surviving_original_points)
    if result.winner == "Army A":
        category = 3
        primary = own
        secondary = D(-result.rounds)
        tertiary = D(0)
    elif result.winner == "Draw":
        category = 2
        primary, secondary, tertiary = enemy_loss, own, D(-result.rounds)
    elif result.winner == "Inconclusive":
        category = 1
        primary, secondary, tertiary = enemy_loss, own, D(-result.rounds)
    else:
        category = 0
        primary, secondary, tertiary = enemy_loss, own, D(-result.rounds)
    return (category, primary, secondary, tertiary, -candidate.index)


def _loss_percentage(initial: int, surviving: int) -> Decimal:
    if initial <= 0:
        return D(0)
    return (D(initial - surviving) / D(initial)) * D(100)


def _explanation(
    output: ArmyBuildOutput | None,
    best: SimulationCandidate,
    trace: AgentTrace,
    budget: int,
) -> str:
    factual = describe_army(
        faction=best.army.faction,
        units=[(unit.unit_id, unit.quantity) for unit in best.army.units if unit.quantity > 0],
        spell_id=best.army.spell_id,
        budget=budget,
        cost=army_point_cost(best.army),
    )
    limit_note = (
        " The agent reached its step limit after these simulations."
        if trace.termination_reason == "max_steps"
        else ""
    )
    if output is None:
        return (
            f"{factual} The agent stopped before a final message. "
            "This is the highest-ranked simulated candidate."
            f"{limit_note}"
        )
    if _same_output(output, best.army) and strategy_matches_army(output.strategy, output, best.army.faction):
        extra = output.strategy.strip()
        if extra and extra not in factual:
            return f"{factual} {extra}{limit_note}"
        return factual + limit_note
    return (
        f"{factual} This is the highest-ranked simulated candidate, "
        f"chosen by the deterministic ranking.{limit_note}"
    )


def _same_output(output: ArmyBuildOutput, army: Army) -> bool:
    left = tuple(sorted((unit.unit_id, unit.quantity) for unit in output.units if unit.quantity > 0))
    right = tuple(sorted((unit.unit_id, unit.quantity) for unit in army.units if unit.quantity > 0))
    return output.faction == army.faction and output.spell_id == army.spell_id and left == right


def _public_army(army: Army, strategy: str) -> dict:
    units = [
        {"unitId": unit.unit_id, "quantity": unit.quantity}
        for unit in army.units
        if unit.quantity > 0
    ]
    return {
        "faction": army.faction,
        "units": units,
        "spellId": army.spell_id,
        "totalPoints": army_point_cost(army),
        "strategy": strategy,
    }


def _candidate_view(candidate: SimulationCandidate, selected_index: int) -> dict:
    result = candidate.result
    return {
        "index": candidate.index,
        "selected": candidate.index == selected_index,
        "army": _public_army(candidate.army, ""),
        "winner": result.winner,
        "status": result.status,
        "victoryClassification": result.victory_classification,
        "rounds": result.rounds,
        "survivingValuePercentage": result.army_a.surviving_value_percentage,
        "enemyLossPercentage": _loss_percentage(
            result.army_b.initial_points, result.army_b.surviving_original_points
        ),
    }

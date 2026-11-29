"""Deterministic group-based battle simulation."""

from simulation.battle import simulate_battle
from simulation.army import ArmyValidationError, calculate_army_cost, interpret_army, validation_errors

__all__ = [
    "ArmyValidationError",
    "calculate_army_cost",
    "interpret_army",
    "simulate_battle",
    "validation_errors",
]

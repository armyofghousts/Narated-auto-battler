"""Shared state for one agent run. Tools read it; they do not trust the model to enforce limits."""

from __future__ import annotations

from dataclasses import dataclass, field

from models.army import Army
from models.battle import BattleResult


@dataclass
class SimulationCandidate:
    army: Army
    result: BattleResult
    index: int


@dataclass
class AgentContext:
    mode: str
    budget: int
    faction: str | None = None
    enemy: Army | None = None
    allow_enemy: bool = False
    baseline_army: Army | None = None
    user_strategy: str = ""
    max_simulations: int | None = None
    simulation_count: int = 0
    candidates: list[SimulationCandidate] = field(default_factory=list)
    modifiers_loaded: bool = False
    spells_loaded: bool = False
    best_army: object | None = None
    best_key: tuple = ()
    proposal_index: int = 0
    rejected_signatures: set[tuple] = field(default_factory=set)
    simulated_signatures: set[tuple] = field(default_factory=set)

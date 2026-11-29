"""Tool-calling agent for army building, optimization, and narration."""

from agent.builder import generate_army
from agent.narrator import deterministic_narration, narrate
from agent.optimizer import optimize_army

__all__ = ["deterministic_narration", "generate_army", "narrate", "optimize_army"]

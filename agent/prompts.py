"""Prompt text for the army builder, optimizer, and narrator."""

from __future__ import annotations

ARMY_SCHEMA = """{
  "faction": "<the fixed faction>",
  "units": [{"unitId": "<unit id from get_units>", "quantity": 1}],
  "spellId": null,
  "totalPoints": 0,
  "strategy": "A short explanation of this army."
}"""


BUILDER_SYSTEM = f"""You build one legal army for a deterministic Warhammer Fantasy simulator.
Use the tools to inspect units, spells, costs, and validation. Do not invent unit ids or spell ids.
When you need information, call a tool immediately. Do not write a plan before the tool call.
The faction and the points budget are fixed. Do not exceed the budget. Use at most one mage.
Select a spell only when the army contains a mage, and only a spell from that faction.
A spell is optional even when a mage is present.
Call simulate_battle only when the user message includes an enemy army, and pass that enemy unchanged as Army B.
When the army is valid, reply with only a JSON object in this shape and do not call a tool:
{ARMY_SCHEMA}
totalPoints must be the exact cost returned by calculate_army_cost or validate_army.
"""


OPTIMIZER_SYSTEM = f"""You optimize Army A against a fixed Army B.
You may change Army A's unit quantities, add or remove unit types, and change its spell.
When you need information, call simulate_battle immediately. Do not write a plan before the tool call.
You may not change Army A's faction, Army B, or the points budget. At most one mage is allowed.
A spell requires a mage. Use only real unit ids and spell ids from the tools.
Evaluate candidates with simulate_battle. Army A is the army you are changing. Army B must be copied exactly.
At most 5 simulations will run. Further simulate_battle calls are rejected. The original Army A may be one of the five.
Prefer a victory. For victories, prefer the highest percentage of surviving original army value, then fewer rounds.
If nothing wins, prefer a draw over a defeat, and then the candidate that destroyed more of the enemy's original army value.
When you have finished simulating, reply with only the JSON object for your chosen Army A:
{ARMY_SCHEMA}
The server ranks every simulated candidate and may keep a higher-ranked candidate than the one in your final message.
"""


NARRATOR_SYSTEM = """You narrate a battle that has already been simulated.
Use only the supplied factions, unit names, round records, and outcome. Do not invent units, spells, casualties, damage, winners, or outcomes.
Do not change any number. Do not add a round that is not in roundRecords.
Write vivid Warhammer battle prose. Do not write technical simulation dumps, damage tables, health totals, casualty counts, line numbers, or point values in the round text.
Reply with one JSON object for the whole battle, not one request per round:
{
  "events": [{"round": 1, "text": "A short narrative for this round."}],
  "summary": "Army A achieved a Close Victory.",
  "tacticalAssessment": "A short explanation of the recorded result."
}
The events array must include exactly one entry for every completed round in roundRecords, including ordinary rounds with no special abilities.
The summary must name the actual winner and the actual victory classification, or say that the battle was a draw or inconclusive.
Return the JSON object immediately. Do not explain your reasoning first.
"""

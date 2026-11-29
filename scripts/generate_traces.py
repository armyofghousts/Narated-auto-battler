"""Run two real Ollama agent tasks and save successful traces.

Usage (from the repository root):

    .\\.venv\\Scripts\\python.exe scripts\\generate_traces.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.client import OllamaUnavailableError
from agent.loop import AgentRunError
from agent.builder import generate_army
from agent.optimizer import optimize_army
from agent.tracing import write_trace
from models.army import Army, ArmyUnit


def main() -> int:
    print("Starting the army builder. This can take several minutes.", flush=True)
    builder_path = ROOT / "traces" / "army_builder_success.json"
    optimizer_path = ROOT / "traces" / "army_optimizer_success.json"
    try:
        army, builder_trace = generate_army(
            faction="The Empire",
            budget=200,
            strategy=(
                "Build a legal Empire army worth at most 200 points. "
                "Use Swordsmen and Spearmen. If points remain, add one Battle Wizard "
                "and select Glittering Robe."
            ),
        )
    except (OllamaUnavailableError, AgentRunError) as exc:
        print(exc)
        print("No trace was written. Start Ollama, pull the configured model, and run this script again.")
        return 1
    if builder_trace.termination_reason != "success":
        print(f"Army builder ended with {builder_trace.termination_reason}. No trace was written.")
        return 1
    write_trace(builder_trace, builder_path)
    print(f"Wrote {builder_path}", flush=True)
    print("Starting the optimizer.", flush=True)

    enemy = Army(
        faction="Greenskins",
        units=[ArmyUnit(unit_id="greenskins_goblins", quantity=10)],
        budget=200,
        name="Army B",
    )
    friendly = Army(
        faction=army.faction,
        units=army.units,
        spell_id=army.spell_id,
        budget=200,
        name="Army A",
    )
    try:
        result = optimize_army(
            army=friendly,
            enemy=enemy,
            budget=200,
            strategy=(
                "You may change Army A quantities. Army B is fixed. "
                "Call simulate_battle at most 5 times, then return the army JSON."
            ),
        )
    except (OllamaUnavailableError, AgentRunError) as exc:
        print(exc)
        print("The builder trace was kept. The optimizer trace was not written.")
        return 1
    trace = result["trace"]
    if result["simulationsPerformed"] < 1:
        print("The optimizer did not simulate a battle. No optimizer trace was written.")
        return 1
    write_trace(trace, optimizer_path)
    print(f"Wrote {optimizer_path}")
    print(f"Optimizer termination: {result['terminationReason']}. Simulations: {result['simulationsPerformed']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Run two real Ollama agent tasks and save successful traces.

Usage (from the repository root):

    .\\.venv\\Scripts\\python.exe scripts\\generate_traces.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Real-time per-step diagnostics for failure analysis (does not change agent logic).
os.environ.setdefault("AGENT_DIAGNOSTICS", "1")
os.environ.setdefault("AGENT_DIAGNOSTICS_DIR", str(ROOT / "traces"))

from agent.client import OllamaUnavailableError
from agent.loop import AgentRunError
from agent.builder import generate_army
from agent.optimizer import optimize_army
from agent.tracing import write_trace
from models.army import Army, ArmyUnit


def main() -> int:
    print("Starting the army builder. This can take several minutes.", flush=True)
    print("Per-step diagnostics: AGENT_DIAGNOSTICS=1 -> traces/*_diagnostics.json", flush=True)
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
    except OllamaUnavailableError as exc:
        print(exc)
        print("No success trace was written. Start Ollama, pull the configured model, and run this script again.")
        return 1
    except AgentRunError as exc:
        print(exc)
        diag_path = ROOT / "traces" / "army_builder_diagnostics.json"
        if diag_path.exists():
            print(f"Diagnostics written to {diag_path}", flush=True)
        if exc.trace.termination_reason == "max_steps":
            print(
                "No success trace was written. The agent exhausted its step limit "
                "(Ollama was reachable). Inspect the diagnostics file for details."
            )
        else:
            print(f"No success trace was written. Termination: {exc.trace.termination_reason}.")
        return 1
    if builder_trace.termination_reason != "success":
        print(f"Army builder ended with {builder_trace.termination_reason}. No trace was written.")
        return 1
    write_trace(builder_trace, builder_path)
    print(
        f"Wrote {builder_path} (steps={len(builder_trace.steps)}, "
        f"termination={builder_trace.termination_reason})",
        flush=True,
    )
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
                "Simulate three different Army A compositions, using each result to revise the next one, "
                "then return the army JSON."
            ),
        )
    except OllamaUnavailableError as exc:
        print(exc)
        print("The builder trace was kept. Start Ollama and re-run to generate the optimizer trace.")
        return 1
    except AgentRunError as exc:
        print(exc)
        if exc.trace.termination_reason == "max_steps":
            print(
                "The builder trace was kept. The optimizer exhausted its step limit "
                "(Ollama was reachable)."
            )
        else:
            print(
                f"The builder trace was kept. Optimizer termination: {exc.trace.termination_reason}."
            )
        return 1
    trace = result["trace"]
    if result["simulationsPerformed"] < 1:
        print("The optimizer did not simulate a battle. No optimizer trace was written.")
        return 1
    write_trace(trace, optimizer_path)
    print(f"Wrote {optimizer_path}")
    print(
        f"Optimizer termination: {result['terminationReason']}. "
        f"Simulations: {result['simulationsPerformed']}. Steps: {len(trace.steps)}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

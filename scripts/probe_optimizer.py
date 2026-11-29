"""Live optimizer probe at a 1000-point budget. Uses the configured Ollama model."""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.loop import AgentRunError
from agent.optimizer import optimize_army
from agent.tracing import write_trace
from models.army import Army, ArmyUnit


def army(faction: str, units: list[tuple[str, int]], budget: int) -> Army:
    return Army(
        faction=faction,
        units=[ArmyUnit(unit_id=unit_id, quantity=quantity) for unit_id, quantity in units],
        budget=budget,
        name=faction,
    )


def show(label: str, payload: dict) -> None:
    units = ", ".join(f"{unit['quantity']} {unit['unitId']}" for unit in payload["units"])
    print(f"{label}: {payload['totalPoints']} pts | {units} | spell={payload['spellId']}", flush=True)


def main() -> int:
    budget = 1000
    original = army("The Empire", [("empire_swordsmen", 40)], budget)
    enemy = army(
        "Greenskins",
        [
            ("greenskins_orc_boyz", 10),
            ("greenskins_orc_boar_boyz", 6),
            ("greenskins_trolls", 3),
            ("greenskins_giant", 1),
            ("greenskins_goblin_archers", 10),
        ],
        budget,
    )
    print("Starting optimizer. Budget 1000. Baseline 40 Swordsmen.", flush=True)
    started = time.perf_counter()
    try:
        result = optimize_army(
            army=original,
            enemy=enemy,
            budget=budget,
            strategy="Improve this army against the Greenskin cavalry, monsters, and archers.",
        )
    except AgentRunError as exc:
        print(f"FAILED {exc.trace.termination_reason}: {exc}", flush=True)
        return 1
    elapsed = time.perf_counter() - started
    show("Original", {"units": [{"unitId": "empire_swordsmen", "quantity": 40}], "totalPoints": 400, "spellId": None})
    for candidate in result["candidates"]:
        mark = " selected" if candidate["selected"] else ""
        show(
            f"Sim {candidate['index']}{mark}",
            candidate["army"],
        )
        print(
            f"  result: {candidate['winner']} / {candidate['victoryClassification']} "
            f"/ rounds {candidate['rounds']} / survival {candidate['survivingValuePercentage']}%",
            flush=True,
        )
    show("Selected", result["army"])
    print(result["explanation"], flush=True)
    print(
        f"termination={result['terminationReason']} simulations={result['simulationsPerformed']} "
        f"seconds={elapsed:.1f}",
        flush=True,
    )
    path = write_trace(result["trace"], ROOT / "traces" / "army_optimizer_success.json")
    print(f"Wrote {path}", flush=True)
    return 0 if result["simulationsPerformed"] >= 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Live army-builder probe. Uses the configured local Ollama model."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.builder import generate_army
from agent.budget_fit import minimum_spend
from agent.loop import AgentRunError
from config import get_settings
from simulation.catalog import get_catalog

OUT = ROOT / "traces" / "builder_budget_probe.json"
BUDGETS = [200, 400, 1000, 2000]


def main() -> None:
    settings = get_settings()
    factions = get_catalog().factions
    rows = []
    print(f"model={settings.ollama_model} steps={settings.agent_max_steps}", flush=True)
    for budget in BUDGETS:
        for faction in factions:
            started = time.perf_counter()
            row = {
                "faction": faction,
                "budget": budget,
                "floor": minimum_spend(budget),
            }
            try:
                army, trace = generate_army(
                    faction=faction,
                    budget=budget,
                    strategy="",
                    allow_enemy=False,
                )
                elapsed = time.perf_counter() - started
                row.update(
                    {
                        "ok": True,
                        "cost": army.total_points,
                        "utilization": round(army.total_points / budget, 4),
                        "steps": len(trace.steps),
                        "seconds": round(elapsed, 1),
                        "termination": trace.termination_reason,
                        "units": [
                            {"unitId": unit.unit_id, "quantity": unit.quantity}
                            for unit in army.units
                        ],
                        "spellId": army.spell_id,
                        "strategy": army.strategy,
                    }
                )
                print(
                    f"OK {faction} {budget} cost={army.total_points} "
                    f"steps={len(trace.steps)} {elapsed:.1f}s {trace.termination_reason}",
                    flush=True,
                )
            except AgentRunError as exc:
                elapsed = time.perf_counter() - started
                row.update(
                    {
                        "ok": False,
                        "seconds": round(elapsed, 1),
                        "steps": len(exc.trace.steps),
                        "termination": exc.trace.termination_reason,
                        "error": str(exc),
                    }
                )
                print(
                    f"FAIL {faction} {budget} steps={len(exc.trace.steps)} "
                    f"{elapsed:.1f}s {exc.trace.termination_reason}: {exc}",
                    flush=True,
                )
            rows.append(row)
            OUT.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    failed = [row for row in rows if not row["ok"]]
    print(f"completed={len(rows)} failed={len(failed)}", flush=True)


if __name__ == "__main__":
    main()

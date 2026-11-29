"""Persist observable agent traces. Hidden reasoning is not stored."""

from __future__ import annotations

import json
from pathlib import Path

from models.agent import AgentTrace
from serialization import to_public


def write_trace(trace: AgentTrace, path: str | Path) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = to_public(trace)
    destination.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return destination

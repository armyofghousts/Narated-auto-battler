"""Environment configuration. Defaults match .env.example."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

_LOADED = False


def _ensure_dotenv() -> None:
    global _LOADED
    if not _LOADED:
        load_dotenv(override=False)
        _LOADED = True


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer.") from exc
    if value < 1:
        raise RuntimeError(f"{name} must be at least 1.")
    return value


@dataclass(frozen=True)
class Settings:
    ollama_host: str
    ollama_model: str
    agent_max_steps: int
    max_optimization_simulations: int
    max_battle_rounds: int
    ollama_timeout_seconds: float
    ollama_num_ctx: int


def get_settings() -> Settings:
    _ensure_dotenv()
    host = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
    model = os.getenv("OLLAMA_MODEL", "qwen3:4b").strip() or "qwen3:4b"
    return Settings(
        ollama_host=host,
        ollama_model=model,
        agent_max_steps=_int_env("AGENT_MAX_STEPS", 20),
        max_optimization_simulations=_int_env("MAX_OPTIMIZATION_SIMULATIONS", 3),
        max_battle_rounds=_int_env("MAX_BATTLE_ROUNDS", 500),
        ollama_timeout_seconds=float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "120")),
        ollama_num_ctx=_int_env("OLLAMA_NUM_CTX", 16384),
    )

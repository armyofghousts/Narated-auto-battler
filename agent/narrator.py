"""Battle narration grounded in recorded simulation events."""

from __future__ import annotations

import json
import re
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

from pydantic import ValidationError

from agent.client import OllamaClient, OllamaUnavailableError
from agent.loop import extract_json_object
from agent.prompts import NARRATOR_SYSTEM
from models.agent import Narration, NarrationBeat
from models.battle import BattleResult
from serialization import to_public
from simulation.catalog import get_catalog
from simulation.precision import D


def narrate(result: BattleResult, client: OllamaClient | None = None) -> Narration:
    fallback = deterministic_narration(result)
    try:
        model = client or OllamaClient(timeout=180)
        if client is None:
            model.retries = 0
    except Exception:
        return fallback
    prompt = _prompt(result)
    messages = [
        {"role": "system", "content": NARRATOR_SYSTEM},
        {"role": "user", "content": prompt},
    ]
    for _attempt in range(2):
        try:
            response = model.chat(messages, tools=None, force_json=True)
        except (OllamaUnavailableError, TimeoutError, OSError):
            return fallback
        except Exception:
            return fallback
        parsed = _parse(response.content, result)
        if parsed is not None:
            return parsed
        messages.append({"role": "assistant", "content": response.content or ""})
        required_rounds = len(result.round_records)
        messages.append(
            {
                "role": "user",
                "content": (
                    "That narration did not match the recorded result. "
                    f"The summary must agree with this outcome: {fallback.summary} "
                    f"Include exactly one narrative event for each of the {required_rounds} completed rounds. "
                    "Write battle prose only. Do not list damage, health, casualties, or line numbers. "
                    "Return only the JSON object."
                ),
            }
        )
    return fallback


def deterministic_narration(result: BattleResult) -> Narration:
    return Narration(
        events=[NarrationBeat(round_number=item["round"], text=item["text"]) for item in _beats(result)],
        summary=_summary(result),
        tactical_assessment=_assessment(result),
        source="deterministic",
    )


def commentary_by_round(narration: Narration, result: BattleResult) -> dict[int, str]:
    """Return AI comments for recorded rounds. Missing or extra rounds are ignored."""
    if narration.source != "ai":
        return {}
    known = {record.round_number for record in result.round_records}
    comments: dict[int, str] = {}
    for event in narration.events:
        text = event.text.strip()
        if event.round_number in known and text:
            comments[event.round_number] = text
    return comments


def _beats(result: BattleResult) -> list[dict]:
    if result.round_records:
        return [{"round": record.round_number, "text": record.text} for record in result.round_records]
    beats = []
    for event in result.events:
        if event.type in {"battle_started", "battle_ended"}:
            beats.append({"round": event.round_number, "text": event.message})
    return beats


def _summary(result: BattleResult) -> str:
    if result.status == "victory":
        return f"{result.winner} achieved a {result.victory_classification}."
    if result.winner == "Draw":
        return "The battle ended in a draw."
    return "The battle ended as inconclusive."


def _assessment(result: BattleResult) -> str:
    sentences = []
    spells = [event.data.get("spellName") for event in result.events if event.type == "spell_activated"]
    spells = [name for name in spells if name]
    if spells:
        sentences.append("Spells recorded in the battle: " + ", ".join(spells) + ".")
    if any(event.type == "cavalry_flanking_activated" for event in result.events):
        sentences.append("Cavalry flanking changed which enemy lines were attacked.")
    destroyed = [event for event in result.events if event.type == "unit_group_destroyed"]
    if len(destroyed) == 1:
        sentences.append("1 unit group was destroyed.")
    elif destroyed:
        sentences.append(f"{len(destroyed)} unit groups were destroyed.")
    if result.status == "victory":
        summary = result.summary_for(result.winner)
        sentences.append(
            f"{result.winner} retained {_percent(summary.surviving_value_percentage)} of its original army value."
        )
    elif result.termination_reason == "stalemate":
        sentences.append("Neither army could damage the other or change the battle.")
    elif result.termination_reason == "mutual_destruction":
        sentences.append("Both armies were destroyed in the same round.")
    else:
        sentences.append("The round limit was reached before either army was destroyed.")
    return " ".join(sentences)


def _percent(value: Decimal) -> str:
    quantized = D(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{quantized}%"


def _prompt(result: BattleResult) -> str:
    payload = {
        "winner": result.winner,
        "status": result.status,
        "victoryClassification": result.victory_classification,
        "rounds": result.rounds,
        "terminationReason": result.termination_reason,
        "armyA": {
            "faction": result.army_a.faction,
            "initialPoints": result.army_a.initial_points,
            "survivingOriginalPoints": result.army_a.surviving_original_points,
            "units": [
                {
                    "unitId": unit.unit_id,
                    "name": unit.name,
                    "initialCount": unit.initial_count,
                    "survivingCount": unit.surviving_count,
                    "casualties": unit.casualties,
                }
                for unit in result.army_a.units
            ],
        },
        "armyB": {
            "faction": result.army_b.faction,
            "initialPoints": result.army_b.initial_points,
            "survivingOriginalPoints": result.army_b.surviving_original_points,
            "units": [
                {
                    "unitId": unit.unit_id,
                    "name": unit.name,
                    "initialCount": unit.initial_count,
                    "survivingCount": unit.surviving_count,
                    "casualties": unit.casualties,
                }
                for unit in result.army_b.units
            ],
        },
        "roundRecords": _round_briefs(result),
    }
    return (
        "Write one JSON narration for this completed battle. "
        "Include exactly one short narrative event for every completed round in roundRecords, "
        "including quiet rounds. Use only these facts. Do not invent units or change any number. "
        "Do not write damage totals, health totals, casualty counts, or line positions in the event text.\n"
        + json.dumps(to_public(payload))
    )


def _round_briefs(result: BattleResult) -> list[dict]:
    briefs = []
    for record in result.round_records:
        briefs.append(
            {
                "round": record.round_number,
                "armyAPressure": "stronger"
                if record.damage_dealt_a > record.damage_dealt_b
                else ("even" if record.damage_dealt_a == record.damage_dealt_b else "weaker"),
                "armyBPressure": "stronger"
                if record.damage_dealt_b > record.damage_dealt_a
                else ("even" if record.damage_dealt_b == record.damage_dealt_a else "weaker"),
                "units": [
                    {
                        "army": unit.army,
                        "name": unit.name,
                        "survivingCount": unit.surviving_count,
                        "casualties": unit.casualties,
                    }
                    for unit in record.units
                ],
                "activeSpells": record.active_spells,
                "specialAbilities": record.special_abilities,
                "destroyedGroups": record.destroyed_groups,
                "lineChanges": record.line_changes,
            }
        )
    return briefs


def _parse(content: str, result: BattleResult) -> Narration | None:
    payload = extract_json_object(content or "")
    if not isinstance(payload, dict):
        return None
    try:
        narration = Narration.model_validate({**payload, "source": "ai"})
    except ValidationError:
        return None
    if not _matches_result(narration, result):
        return None
    return narration


def _matches_result(narration: Narration, result: BattleResult) -> bool:
    if not narration.events or not narration.summary.strip() or not narration.tactical_assessment.strip():
        return False
    summary = narration.summary.lower()
    if result.status == "victory":
        if result.winner.lower() not in summary or (result.victory_classification or "").lower() not in summary:
            return False
    elif result.winner == "Draw":
        if "draw" not in summary:
            return False
    elif "inconclusive" not in summary:
        return False
    known_rounds = {record.round_number for record in result.round_records}
    if any(event.round_number not in known_rounds for event in narration.events):
        return False
    covered = {
        event.round_number
        for event in narration.events
        if event.round_number in known_rounds and event.text.strip()
    }
    if known_rounds and covered != known_rounds:
        return False
    combined = " ".join(
        [narration.summary, narration.tactical_assessment, *(event.text for event in narration.events)]
    )
    if not _outcome_matches(combined, result):
        return False
    if _mentions_foreign_name(combined, result):
        return False
    return _numbers_match(combined, result)


def _outcome_matches(text: str, result: BattleResult) -> bool:
    lowered = text.lower()
    classes = ("decisive victory", "close victory", "pyrrhic victory")
    mentioned = [name for name in classes if name in lowered]
    if result.status == "victory":
        actual = (result.victory_classification or "").lower()
        if any(name != actual for name in mentioned):
            return False
        loser = "army b" if result.winner == "Army A" else "army a"
        if f"{loser} achieved" in lowered or f"{loser} won" in lowered:
            return False
        other = "Army B" if result.winner == "Army A" else "Army A"
        loser_faction = result.summary_for(other).faction.lower()
        if f"{loser_faction} won" in lowered or f"{loser_faction} achieved" in lowered:
            return False
        return True
    if any(name in lowered for name in classes):
        return False
    if "army a achieved" in lowered or "army b achieved" in lowered:
        return False
    return True


def _mentions_foreign_name(text: str, result: BattleResult) -> bool:
    lowered = text.lower()
    present = {
        result.army_a.faction.lower(),
        result.army_b.faction.lower(),
        *(unit.name.lower() for unit in result.army_a.units),
        *(unit.name.lower() for unit in result.army_b.units),
    }
    allowed_spells = {name.lower() for record in result.round_records for name in record.active_spells}
    for event in result.events:
        spell_name = event.data.get("spellName")
        if isinstance(spell_name, str):
            allowed_spells.add(spell_name.lower())
    catalog = get_catalog()
    foreign = [faction for faction in catalog.factions if faction.lower() not in present]
    foreign.extend(unit.name for unit in catalog.units if unit.name.lower() not in present)
    foreign.extend(spell.name for spell in catalog.spells if spell.name.lower() not in allowed_spells)
    for name in sorted(foreign, key=len, reverse=True):
        if name.lower() in lowered:
            return True
    return False


def _numbers_match(text: str, result: BattleResult) -> bool:
    integers, decimals = _allowed_numbers(result)
    for token in re.findall(r"\d+(?:\.\d+)?", text):
        if "." in token:
            value = Decimal(token).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            if value not in decimals:
                return False
        elif int(token) not in integers:
            return False
    return True


def _allowed_numbers(result: BattleResult) -> tuple[set[int], set[Decimal]]:
    integers: set[int] = set(range(0, result.rounds + 1))
    decimals: set[Decimal] = set()

    def add(value) -> None:
        if isinstance(value, bool) or value is None:
            return
        if isinstance(value, int):
            integers.add(value)
            return
        if isinstance(value, float):
            amount = Decimal(str(value)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            decimals.add(amount)
            integers.add(int(amount.to_integral_value(rounding=ROUND_HALF_UP)))
            integers.add(int(amount.to_integral_value(rounding=ROUND_DOWN)))
            return
        if isinstance(value, str):
            for token in re.findall(r"\d+(?:\.\d+)?", value):
                if "." in token:
                    decimals.add(Decimal(token).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
                else:
                    integers.add(int(token))
            return
        if isinstance(value, dict):
            for item in value.values():
                add(item)
            return
        if isinstance(value, list):
            for item in value:
                add(item)

    add(to_public(result))
    return integers, decimals

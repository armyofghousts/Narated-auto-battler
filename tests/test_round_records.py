"""Round records and playback stay tied to the deterministic simulation."""

import json
from decimal import Decimal
from pathlib import Path

from agent.client import ModelResponse, OllamaUnavailableError
from agent.narrator import commentary_by_round, narrate
from tests.helpers import army, fight, state
from tests.test_agent import ScriptedClient

ROOT = Path(__file__).resolve().parents[1]


def _melee():
    return fight(
        army("The Empire", [("empire_swordsmen", 13)]),
        army("Greenskins", [("greenskins_orc_boyz", 7)]),
        None,
    )


def test_exactly_one_record_per_completed_round():
    result = _melee()
    assert result.rounds == 18
    assert result.winner == "Army A"
    assert result.victory_classification == "Close Victory"
    assert len(result.round_records) == 18
    assert [record.round_number for record in result.round_records] == list(range(1, 19))
    assert len(result.damage_timeline) == 18


def test_round_health_surviving_quantities_and_casualties():
    result = _melee()
    first = result.round_records[0]
    assert first.damage_dealt_a == Decimal("65")
    assert first.damage_received_a == Decimal("84")
    assert first.damage_dealt_b == Decimal("84")
    assert first.damage_received_b == Decimal("65")
    assert first.health_a == Decimal("1216")
    assert first.health_b == Decimal("705")
    assert first.soldiers_a == 13
    assert first.soldiers_b == 7
    swords = next(unit for unit in first.units if unit.unit_id == "empire_swordsmen")
    boyz = next(unit for unit in first.units if unit.unit_id == "greenskins_orc_boyz")
    assert swords.surviving_count == 13
    assert swords.casualties == 0
    assert swords.current_health == Decimal("1216")
    assert boyz.surviving_count == 7
    assert boyz.casualties == 0
    assert boyz.current_health == Decimal("705")

    previous = {"empire_swordsmen": 13, "greenskins_orc_boyz": 7}
    totals = {"empire_swordsmen": 0, "greenskins_orc_boyz": 0}
    for record in result.round_records:
        assert record.health_a == sum(
            (unit.current_health for unit in record.units if unit.army == "Army A"),
            Decimal(0),
        )
        assert record.health_b == sum(
            (unit.current_health for unit in record.units if unit.army == "Army B"),
            Decimal(0),
        )
        for unit in record.units:
            assert unit.casualties == max(0, previous[unit.unit_id] - unit.surviving_count)
            totals[unit.unit_id] += unit.casualties
            previous[unit.unit_id] = unit.surviving_count
    last = result.round_records[-1]
    for unit in last.units:
        final = state(result, "A" if unit.army == "Army A" else "B", unit.unit_id)
        assert unit.current_health == final.current_health
        assert unit.surviving_count == final.surviving_count
        assert totals[unit.unit_id] == final.initial_count - final.surviving_count


def test_rounds_without_special_events_are_still_recorded():
    result = _melee()
    assert len(result.events) < result.rounds
    for record in result.round_records[:17]:
        assert record.active_spells == []
        assert record.special_abilities == []
        assert record.destroyed_groups == []
        assert record.line_changes == []
        assert record.soldiers_a > 0
        assert record.soldiers_b > 0
    assert any("Orc Boyz" in message for message in result.round_records[-1].destroyed_groups)


def test_repeated_spell_effects_are_recorded_on_every_round():
    result = fight(
        army("The Empire", [("empire_swordsmen", 10), ("empire_battle_wizard", 1)], "flame_storm"),
        army("Greenskins", [("greenskins_orc_boyz", 7)]),
        None,
    )
    assert result.rounds > 1
    assert len(result.round_records) == result.rounds
    damage_notes = []
    for record in result.round_records:
        assert record.active_spells == ["Flame Storm"]
        magic = [note for note in record.special_abilities if note.startswith("Flame Storm deals")]
        assert magic
        damage_notes.extend(magic)
    assert len(damage_notes) == result.rounds


def test_regeneration_is_recorded_from_the_round():
    result = fight(
        army("The Empire", [("empire_swordsmen", 10)]),
        army("Greenskins", [("greenskins_trolls", 1)]),
        1,
    )
    record = result.round_records[0]
    assert any(note == "Trolls regenerated." for note in record.special_abilities)
    troll = next(unit for unit in record.units if unit.unit_id == "greenskins_trolls")
    assert troll.current_health == state(result, "B", "greenskins_trolls").current_health


def test_stalemate_has_no_completed_round():
    result = fight(
        army("The Empire", [("empire_battle_wizard", 1)]),
        army("High Elves", [("high_elves_mage", 1)]),
        None,
    )
    assert result.rounds == 0
    assert result.round_records == []


def test_playback_without_ollama_uses_the_records():
    result = _melee()
    narration = narrate(result, ScriptedClient([OllamaUnavailableError("Ollama is not available.")]))
    assert narration.source == "deterministic"
    assert len(narration.events) == 18
    assert commentary_by_round(narration, result) == {}
    assert [event.round_number for event in narration.events] == list(range(1, 19))


def test_incomplete_ai_narration_is_rejected():
    result = _melee()
    incomplete = {
        "events": [
            {
                "round": 1,
                "text": "The Swordsmen and the Orc Boyz are still fighting.",
            }
        ],
        "summary": "Army A achieved a Close Victory.",
        "tacticalAssessment": "Army A kept enough of its original army to win.",
    }
    narration = narrate(
        result,
        ScriptedClient(
            [
                ModelResponse(content=json.dumps(incomplete)),
                ModelResponse(content=json.dumps(incomplete)),
            ]
        ),
    )
    assert narration.source == "deterministic"
    assert commentary_by_round(narration, result) == {}
    assert [record.round_number for record in result.round_records] == list(range(1, 19))


def test_complete_ai_narration_covers_every_round():
    result = _melee()
    events = [
        {"round": record.round_number, "text": f"The fighting continues in round {record.round_number}."}
        for record in result.round_records
    ]
    narration = narrate(
        result,
        ScriptedClient(
            [
                ModelResponse(
                    content=json.dumps(
                        {
                            "events": events,
                            "summary": "Army A achieved a Close Victory.",
                            "tacticalAssessment": "Army A kept enough of its original army to win.",
                        }
                    )
                )
            ]
        ),
    )
    assert narration.source == "ai"
    assert len(narration.events) == len(result.round_records)
    assert set(commentary_by_round(narration, result)) == {
        record.round_number for record in result.round_records
    }


def test_invalid_ai_narration_is_rejected():
    result = _melee()
    payloads = [
        {
            "events": [{"round": 1, "text": "Army A lost 5000 soldiers."}],
            "summary": "Army A achieved a Close Victory.",
            "tacticalAssessment": "The recorded casualties decide the battle.",
        },
        {
            "events": [{"round": 1, "text": "High Elves decided the battle."}],
            "summary": "Army A achieved a Close Victory.",
            "tacticalAssessment": "The recorded army won.",
        },
        {
            "events": [{"round": 1, "text": "Phoenix Guard joined the line."}],
            "summary": "Army A achieved a Close Victory.",
            "tacticalAssessment": "The recorded army won.",
        },
        {
            "events": [{"round": 99, "text": "The Swordsmen keep fighting."}],
            "summary": "Army A achieved a Close Victory.",
            "tacticalAssessment": "The recorded army won.",
        },
        {
            "events": [{"round": 18, "text": "Greenskins won the field."}],
            "summary": "Army B achieved a Decisive Victory.",
            "tacticalAssessment": "The recorded army won.",
        },
    ]
    for payload in payloads:
        narration = narrate(result, ScriptedClient([ModelResponse(content=json.dumps(payload)), ModelResponse(content=json.dumps(payload))]))
        assert narration.source == "deterministic"
        assert len(narration.events) == len(result.round_records)
        assert commentary_by_round(narration, result) == {}


def test_simulate_returns_records_without_calling_narration(monkeypatch):
    from app import create_app

    def explode(_result):
        raise AssertionError("Simulation must not request narration.")

    monkeypatch.setattr("app.narrate", explode)
    client = create_app().test_client()
    response = client.post(
        "/api/battle/simulate",
        json={
            "budget": 500,
            "armyA": {
                "faction": "The Empire",
                "units": [{"unitId": "empire_swordsmen", "quantity": 10}],
                "spellId": None,
            },
            "armyB": {
                "faction": "Greenskins",
                "units": [{"unitId": "greenskins_goblins", "quantity": 1}],
                "spellId": None,
            },
        },
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body["winner"] == "Army A"
    assert body["victoryClassification"] == "Decisive Victory"
    assert len(body["roundRecords"]) == body["rounds"] == 1
    assert body["roundRecords"][0]["soldiersA"] == 10
    assert body["roundRecords"][0]["soldiersB"] == 0
    assert body["deterministicSummary"]
    assert body["deterministicAssessment"]
    assert "winner" not in body["roundRecords"][0]


def test_battle_start_does_not_wait_for_narration():
    script = (ROOT / "static" / "js" / "builder.js").read_text(encoding="utf-8")
    start = script.split('getElementById("start-battle").addEventListener')[1].split("Promise.all")[0]
    assert "/api/battle/simulate" in start
    assert "/api/battle/narrate" not in start
    assert 'window.location.href = "/battle"' in start
    battle = (ROOT / "static" / "js" / "battle.js").read_text(encoding="utf-8")
    assert "/api/battle/narrate" in battle
    assert "roundRecords" in battle
    assert "await api(\"/api/battle/narrate\"" not in battle
    assert "startPlayback()" in battle
    assert "Generating AI battle narration..." in battle


def test_final_results_stay_hidden_until_playback_finishes():
    html = (ROOT / "templates" / "battle_results.html").read_text(encoding="utf-8")
    script = (ROOT / "static" / "js" / "battle.js").read_text(encoding="utf-8")
    assert 'id="final-results" hidden' in html
    assert "Playback speed" not in html
    assert 'id="speed"' not in html
    assert "8000" in script
    assert ">Next Round<" in html
    assert ">Pause<" in html
    assert ">Resume<" in html
    assert ">Skip to Results<" in html
    assert script.count("finalResults.hidden = false") == 1
    play = script.split("function play")[1].split("function renderStatus")[0]
    start = play.split("function startPlayback")[1].split("function applyStory")[0]
    assert start.index("revealed = 1") < start.index("schedule();")
    assert "finish();" in start.split("revealed = 1")[0]


def test_battle_page_shows_ai_only_round_narration():
    html = (ROOT / "templates" / "battle_results.html").read_text(encoding="utf-8")
    script = (ROOT / "static" / "js" / "battle.js").read_text(encoding="utf-8")
    assert 'id="narration-status"' in html
    assert "Generating AI battle narration..." in html
    assert "AI Tactical Assessment" in html
    assert "AI narration ready." in script
    assert "AI narration unavailable." in script
    assert "Combat Details" not in script
    assert "combat-details" not in script
    assert "record.text" not in script
    assert "ai-narration" in script
    assert "round-narration" in script
    assert "/api/battle/narrate" in script
    assert "await api(\"/api/battle/narrate\"" not in script
    assert "startPlayback()" in script
    assert "Generating AI battle narration..." in script


def test_thinking_mode_stays_disabled():
    source = (ROOT / "agent" / "client.py").read_text(encoding="utf-8")
    assert '"think": False' in source

"""HTTP API tests. AI routes use stand-ins so Ollama is not required."""

import pytest

from agent.client import OllamaUnavailableError
from agent.loop import AgentRunError
from agent.narrator import deterministic_narration
from models.agent import AgentTrace, ArmyBuildOutput


@pytest.fixture
def client():
    from app import create_app

    return create_app().test_client()


def _army(unit_id, quantity, faction, spell=None):
    return {
        "faction": faction,
        "units": [{"unitId": unit_id, "quantity": quantity}],
        "spellId": spell,
    }


def test_pages_render(client):
    for path in ("/", "/army-builder", "/battle"):
        response = client.get(path)
        assert response.status_code == 200
        assert b"Warhammer" in response.data or b"Army" in response.data or b"Battle" in response.data


def test_factions_units_and_spells(client):
    factions = client.get("/api/factions").get_json()
    assert factions["factions"] == ["The Empire", "High Elves", "Warriors of Chaos", "Greenskins"]
    units = client.get("/api/units", query_string={"faction": "The Empire"}).get_json()
    assert len(units["units"]) == 10
    assert units["units"][0]["image"] is None
    spells = client.get("/api/spells", query_string={"faction": "Greenskins"}).get_json()
    assert len(spells["spells"]) == 3
    missing = client.get("/api/units")
    assert missing.status_code == 400
    unknown = client.get("/api/spells", query_string={"faction": "Skaven"})
    assert unknown.status_code == 404
    modifiers = client.get("/api/combat-modifiers")
    assert modifiers.status_code == 200
    assert "damageFormula" in modifiers.get_json()


def test_validate_and_cost(client):
    valid = client.post(
        "/api/army/validate",
        json={**_army("empire_swordsmen", 10, "The Empire"), "budget": 200, "name": "Army A"},
    )
    assert valid.status_code == 200
    assert valid.get_json()["valid"] is True
    assert valid.get_json()["totalPoints"] == 100
    exceeded = client.post(
        "/api/army/validate",
        json={**_army("empire_swordsmen", 30, "The Empire"), "budget": 200},
    )
    body = exceeded.get_json()
    assert body["valid"] is False
    assert body["budgetExceeded"] is True
    empty = client.post("/api/army/validate", json={"faction": "The Empire", "units": [], "budget": 200})
    assert empty.get_json()["valid"] is False
    cost = client.post(
        "/api/army/cost",
        json={**_army("high_elves_archers", 4, "High Elves"), "budget": 100},
    )
    assert cost.get_json()["totalPoints"] == 60
    assert cost.get_json()["remainingPoints"] == 40


def test_simulate_and_narrate_without_calling_the_model(client, monkeypatch):
    monkeypatch.setattr(
        "app.narrate",
        lambda result: deterministic_narration(result),
    )
    response = client.post(
        "/api/battle/simulate",
        json={
            "budget": 500,
            "armyA": _army("empire_swordsmen", 10, "The Empire"),
            "armyB": _army("greenskins_goblins", 1, "Greenskins"),
        },
    )
    assert response.status_code == 200
    result = response.get_json()
    assert result["winner"] == "Army A"
    assert result["victoryClassification"] == "Decisive Victory"
    narration = client.post("/api/battle/narrate", json={"result": result})
    assert narration.status_code == 200
    story = narration.get_json()
    assert story["source"] == "deterministic"
    assert "Army A" in story["summary"]
    assert story["events"]


def test_invalid_army_cannot_start_a_battle(client):
    response = client.post(
        "/api/battle/simulate",
        json={
            "budget": 50,
            "armyA": _army("empire_great_cannon", 1, "The Empire"),
            "armyB": _army("greenskins_goblins", 1, "Greenskins"),
        },
    )
    assert response.status_code == 422
    assert "budget" in response.get_json()["error"].lower() or response.get_json()["details"]


def test_generate_reports_ollama_outage(client, monkeypatch):
    def down(**_kwargs):
        raise OllamaUnavailableError("Ollama is not available.")

    monkeypatch.setattr("app.generate_army", down)
    response = client.post(
        "/api/army/generate",
        json={"faction": "The Empire", "budget": 200, "strategy": "Hold the line."},
    )
    assert response.status_code == 503
    assert "Ollama" in response.get_json()["error"]


def test_generate_returns_the_agent_army(client, monkeypatch):
    output = ArmyBuildOutput(
        faction="The Empire",
        units=[{"unitId": "empire_swordsmen", "quantity": 10}],
        spellId=None,
        totalPoints=100,
        strategy="A line of Swordsmen.",
    )
    trace = AgentTrace(
        task="army_builder",
        model="scripted-model",
        input={"budget": 200},
        termination_reason="success",
        final_output={"faction": "The Empire"},
    )

    def fake(**_kwargs):
        return output, trace

    monkeypatch.setattr("app.generate_army", fake)
    response = client.post("/api/army/generate", json={"faction": "The Empire", "budget": 200})
    assert response.status_code == 200
    body = response.get_json()
    assert body["army"]["totalPoints"] == 100
    assert body["trace"]["terminationReason"] == "success"


def test_agent_reports_unavailable_ollama_as_503(client, monkeypatch):
    trace = AgentTrace(
        task="army_builder",
        model="qwen3:4b",
        input={},
        termination_reason="ollama_unavailable",
    )

    def fail(**_kwargs):
        raise AgentRunError("Ollama is not available.", trace)

    monkeypatch.setattr("app.generate_army", fail)
    response = client.post("/api/army/generate", json={"faction": "The Empire", "budget": 200})
    assert response.status_code == 503
    assert response.get_json()["terminationReason"] == "ollama_unavailable"


def test_generate_step_limit_is_an_error(client, monkeypatch):
    trace = AgentTrace(
        task="army_builder",
        model="scripted-model",
        input={},
        termination_reason="max_steps",
    )

    def fail(**_kwargs):
        raise AgentRunError(
            "The agent reached the maximum of 20 steps without producing a valid army. "
            "Last issues: The response did not contain a JSON object. "
            "This is an agent loop failure, not an Ollama outage.",
            trace,
        )

    monkeypatch.setattr("app.generate_army", fail)
    response = client.post("/api/army/generate", json={"faction": "High Elves", "budget": 300})
    assert response.status_code == 422
    body = response.get_json()
    assert body["terminationReason"] == "max_steps"
    assert "not an Ollama outage" in body["error"]
    assert "Start Ollama" not in body["error"]


def test_optimize_requires_permission(client):
    response = client.post(
        "/api/army/optimize",
        json={
            "budget": 200,
            "allowEnemyInfo": False,
            "army": _army("empire_swordsmen", 10, "The Empire"),
            "enemy": _army("greenskins_goblins", 10, "Greenskins"),
        },
    )
    assert response.status_code == 403


def test_budget_above_the_technical_limit_is_rejected(client):
    response = client.post(
        "/api/army/validate",
        json={**_army("empire_swordsmen", 1, "The Empire"), "budget": 1000001},
    )
    assert response.status_code == 422

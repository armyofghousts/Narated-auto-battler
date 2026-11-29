"""Agent loop tests use a scripted model. They do not call Ollama."""

import json
from pathlib import Path

import pytest

from agent.client import ModelResponse, OllamaClient, OllamaUnavailableError, ToolCall
from agent.context import AgentContext, SimulationCandidate
from agent.loop import AgentRunError, run_agent
from agent.narrator import deterministic_narration, narrate
from agent.optimizer import _rank_key, optimize_army
from agent.prompts import BUILDER_SYSTEM
from agent.tools import execute_tool
from agent.tracing import write_trace
from models.agent import ArmyBuildOutput
from tests.helpers import army, fight


class ScriptedClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.model = "scripted-model"
        self.calls = []

    def chat(self, messages, tools=None, force_json=False):
        self.calls.append({"messages": messages, "tools": tools, "force_json": force_json})
        if not self.responses:
            raise AssertionError("The scripted model ran out of responses.")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _final_empire(quantity=10, points=None, strategy="A line of Swordsmen."):
    points = quantity * 10 if points is None else points
    return ModelResponse(
        content=json.dumps(
            {
                "faction": "The Empire",
                "units": [{"unitId": "empire_swordsmen", "quantity": quantity}],
                "spellId": None,
                "totalPoints": points,
                "strategy": strategy,
            }
        )
    )


def _run_builder(client, budget=200, max_steps=8):
    context = AgentContext(mode="builder", budget=budget, faction="The Empire")

    def validate(output: ArmyBuildOutput):
        from agent.builder import _validate_built_army

        return _validate_built_army(output, "The Empire", budget)

    return run_agent(
        task="army_builder",
        system_prompt=BUILDER_SYSTEM,
        user_prompt="Faction: The Empire\nMaximum points: 200",
        output_model=ArmyBuildOutput,
        context=context,
        validate_output=validate,
        trace_input={"faction": "The Empire", "budget": budget},
        client=client,
        max_steps=max_steps,
        model_name="scripted-model",
    )


def test_successful_tool_call_then_army():
    client = ScriptedClient(
        [
            ModelResponse(
                content="",
                tool_calls=[ToolCall(name="get_units", arguments={"faction": "The Empire"})],
            ),
            _final_empire(),
        ]
    )
    output, trace = _run_builder(client)
    assert output.total_points == 100
    assert output.units[0].unit_id == "empire_swordsmen"
    assert trace.termination_reason == "success"
    assert trace.steps[0].tool_calls[0]["name"] == "get_units"
    assert trace.steps[0].tool_calls[0]["result"]["ok"] is True
    assert len(trace.steps[0].tool_calls[0]["result"]["units"]) == 10


def test_invalid_tool_arguments_are_returned_and_the_agent_continues():
    client = ScriptedClient(
        [
            ModelResponse(content="", tool_calls=[ToolCall(name="get_units", arguments={})]),
            _final_empire(),
        ]
    )
    output, trace = _run_builder(client)
    result = trace.steps[0].tool_calls[0]["result"]
    assert result["ok"] is False
    assert "Invalid arguments" in result["error"]
    assert output.faction == "The Empire"
    assert trace.termination_reason == "success"


def test_unknown_tool_is_rejected():
    client = ScriptedClient(
        [
            ModelResponse(content="", tool_calls=[ToolCall(name="invent_unit", arguments={})]),
            _final_empire(),
        ]
    )
    _, trace = _run_builder(client)
    result = trace.steps[0].tool_calls[0]["result"]
    assert result["ok"] is False
    assert "Unknown tool" in result["error"]


def test_tool_execution_error_is_returned_to_the_model(monkeypatch):
    def explode(data, context):
        raise RuntimeError("catalog exploded")

    monkeypatch.setitem(
        __import__("agent.tools", fromlist=["_HANDLERS"])._HANDLERS,
        "get_units",
        (__import__("agent.tools", fromlist=["FactionInput"]).FactionInput, explode),
    )
    client = ScriptedClient(
        [
            ModelResponse(
                content="",
                tool_calls=[ToolCall(name="get_units", arguments={"faction": "The Empire"})],
            ),
            _final_empire(),
        ]
    )
    output, trace = _run_builder(client)
    assert "Tool execution failed" in trace.steps[0].tool_calls[0]["result"]["error"]
    assert output.total_points == 100


def test_invalid_output_is_corrected_on_the_next_step():
    client = ScriptedClient(
        [
            ModelResponse(content="Here is my army, but not as JSON."),
            _final_empire(),
        ]
    )
    output, trace = _run_builder(client)
    assert trace.steps[0].validation_errors
    assert "JSON" in trace.steps[0].validation_errors[0]
    assert trace.validation_errors
    assert output.strategy == "A line of Swordsmen."
    assert trace.termination_reason == "success"
    feedback = client.calls[1]["messages"][-1]["content"]
    assert "invalid" in feedback.lower()


def test_wrong_total_points_is_rejected_then_corrected():
    client = ScriptedClient([_final_empire(points=999), _final_empire(points=100)])
    output, trace = _run_builder(client)
    assert any("totalPoints" in error for error in trace.steps[0].validation_errors)
    assert output.total_points == 100


def test_max_steps_terminates():
    calls = [
        ModelResponse(
            content="",
            tool_calls=[ToolCall(name="get_units", arguments={"faction": "The Empire"})],
        )
        for _ in range(5)
    ]
    client = ScriptedClient(calls)
    with pytest.raises(AgentRunError) as caught:
        _run_builder(client, max_steps=3)
    assert caught.value.trace.termination_reason == "max_steps"
    assert len(caught.value.trace.steps) == 3


def test_builder_refuses_enemy_simulation_without_permission():
    context = AgentContext(mode="builder", budget=200, faction="The Empire", allow_enemy=False)
    result = execute_tool(
        "simulate_battle",
        {
            "armyA": {"faction": "The Empire", "units": [{"unitId": "empire_swordsmen", "quantity": 10}]},
            "armyB": {"faction": "Greenskins", "units": [{"unitId": "greenskins_goblins", "quantity": 10}]},
        },
        context,
    )
    assert result["ok"] is False
    assert "not permitted" in result["error"]


def test_string_tool_arguments_are_parsed():
    context = AgentContext(mode="builder", budget=200, faction="The Empire")
    result = execute_tool("get_spells", '{"faction": "High Elves"}', context)
    assert result["ok"] is True
    assert len(result["spells"]) == 3


def test_optimizer_enforces_five_simulations_and_python_ranking():
    enemy = {
        "faction": "Greenskins",
        "units": [{"unitId": "greenskins_goblins", "quantity": 10}],
    }
    weak = {
        "faction": "The Empire",
        "units": [{"unitId": "empire_swordsmen", "quantity": 10}],
    }
    strong = {
        "faction": "The Empire",
        "units": [{"unitId": "empire_swordsmen", "quantity": 30}],
    }
    responses = [
        ModelResponse(content="", tool_calls=[ToolCall("simulate_battle", {"armyA": weak, "armyB": enemy})]),
        ModelResponse(content="", tool_calls=[ToolCall("simulate_battle", {"armyA": strong, "armyB": enemy})]),
    ]
    for _ in range(4):
        responses.append(
            ModelResponse(content="", tool_calls=[ToolCall("simulate_battle", {"armyA": strong, "armyB": enemy})])
        )
    responses.append(_final_empire(quantity=10, points=100, strategy="Keep the smaller line."))
    client = ScriptedClient(responses)
    result = optimize_army(
        army=army("The Empire", [("empire_swordsmen", 10)], budget=500),
        enemy=army("Greenskins", [("greenskins_goblins", 10)], budget=500),
        budget=500,
        client=client,
        max_simulations=5,
        max_steps=12,
    )
    assert result["simulationsPerformed"] == 5
    assert result["selectedIndex"] == 2
    assert result["army"]["units"] == [{"unitId": "empire_swordsmen", "quantity": 30}]
    assert result["army"]["totalPoints"] == 300
    rejected = [step for step in result["trace"].steps if step.tool_calls and step.tool_calls[0]["result"]["ok"] is False]
    assert rejected
    assert "Maximum of 5" in rejected[-1].tool_calls[0]["result"]["error"]
    assert "highest-ranked" in result["explanation"]


def test_optimizer_ignores_a_simulation_that_changes_the_enemy():
    enemy = {"faction": "Greenskins", "units": [{"unitId": "greenskins_goblins", "quantity": 10}]}
    changed = {"faction": "Greenskins", "units": [{"unitId": "greenskins_goblins", "quantity": 1}]}
    friendly = {"faction": "The Empire", "units": [{"unitId": "empire_swordsmen", "quantity": 10}]}
    client = ScriptedClient(
        [
            ModelResponse(
                content="",
                tool_calls=[ToolCall("simulate_battle", {"armyA": friendly, "armyB": changed})],
            ),
            ModelResponse(
                content="",
                tool_calls=[ToolCall("simulate_battle", {"armyA": friendly, "armyB": enemy})],
            ),
            _final_empire(),
        ]
    )
    result = optimize_army(
        army=army("The Empire", [("empire_swordsmen", 10)], budget=200),
        enemy=army("Greenskins", [("greenskins_goblins", 10)], budget=200),
        budget=200,
        client=client,
        max_simulations=5,
    )
    assert result["simulationsPerformed"] == 1
    assert result["trace"].steps[0].tool_calls[0]["result"]["ok"] is False


def test_ranking_prefers_victory_then_survival_then_speed():
    fast = SimulationCandidate(
        army("The Empire", [("empire_swordsmen", 30)]),
        fight(army("The Empire", [("empire_swordsmen", 30)]), army("Greenskins", [("greenskins_goblins", 1)]), None),
        4,
    )
    slow = SimulationCandidate(
        army("The Empire", [("empire_swordsmen", 10)]),
        fight(army("The Empire", [("empire_swordsmen", 10)]), army("Greenskins", [("greenskins_goblins", 10)]), None),
        3,
    )
    partial = SimulationCandidate(
        army("The Empire", [("empire_flagellants", 10)]),
        fight(army("The Empire", [("empire_flagellants", 10)]), army("Greenskins", [("greenskins_orc_boyz", 8)]), None),
        2,
    )
    draw = SimulationCandidate(
        army("The Empire", [("empire_battle_wizard", 1)]),
        fight(army("The Empire", [("empire_battle_wizard", 1)]), army("High Elves", [("high_elves_mage", 1)]), None),
        5,
    )
    inconclusive = SimulationCandidate(
        army("The Empire", [("empire_swordsmen", 10)]),
        fight(army("The Empire", [("empire_swordsmen", 10)]), army("High Elves", [("high_elves_spearmen", 10)]), 1),
        6,
    )
    bloody_loss = SimulationCandidate(
        army("The Empire", [("empire_swordsmen", 15)]),
        fight(army("The Empire", [("empire_swordsmen", 15)]), army("Greenskins", [("greenskins_orc_boyz", 12)]), None),
        7,
    )
    clean_loss = SimulationCandidate(
        army("The Empire", [("empire_swordsmen", 10)]),
        fight(army("The Empire", [("empire_swordsmen", 10)]), army("Greenskins", [("greenskins_orc_boyz", 10)]), None),
        8,
    )
    ordered = sorted(
        [clean_loss, bloody_loss, inconclusive, draw, partial, slow, fast],
        key=_rank_key,
        reverse=True,
    )
    assert [item.index for item in ordered] == [4, 3, 2, 5, 6, 7, 8]
    assert ordered[0].result.winner == "Army A"
    assert ordered[3].result.winner == "Draw"
    assert ordered[4].result.winner == "Inconclusive"
    assert ordered[5].result.winner == "Army B"


def test_earlier_candidate_wins_an_exact_tie():
    result = fight(
        army("The Empire", [("empire_swordsmen", 10)]),
        army("Greenskins", [("greenskins_goblins", 1)]),
        None,
    )
    first = SimulationCandidate(army("The Empire", [("empire_swordsmen", 10)]), result, 1)
    second = SimulationCandidate(army("The Empire", [("empire_swordsmen", 10)]), result, 2)
    assert max([second, first], key=_rank_key).index == 1


def test_optimizer_returns_candidates_when_steps_run_out():
    enemy = {"faction": "Greenskins", "units": [{"unitId": "greenskins_goblins", "quantity": 1}]}
    friendly = {"faction": "The Empire", "units": [{"unitId": "empire_swordsmen", "quantity": 10}]}
    client = ScriptedClient(
        [
            ModelResponse(
                content="",
                tool_calls=[ToolCall("simulate_battle", {"armyA": friendly, "armyB": enemy})],
            ),
            ModelResponse(
                content="",
                tool_calls=[ToolCall("get_units", arguments={"faction": "The Empire"})],
            ),
        ]
    )
    result = optimize_army(
        army=army("The Empire", [("empire_swordsmen", 10)], budget=200),
        enemy=army("Greenskins", [("greenskins_goblins", 1)], budget=200),
        budget=200,
        client=client,
        max_steps=2,
        max_simulations=5,
    )
    assert result["terminationReason"] == "max_steps"
    assert result["simulationsPerformed"] == 1
    assert result["army"]["units"][0]["quantity"] == 10


def test_ollama_unavailable(monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "http://127.0.0.1:9")
    monkeypatch.setenv("OLLAMA_TIMEOUT_SECONDS", "1")
    from config import get_settings

    client = OllamaClient(host="http://127.0.0.1:9", timeout=1)
    with pytest.raises(AgentRunError) as caught:
        _run_builder(client, max_steps=2)
    assert caught.value.trace.termination_reason == "ollama_unavailable"
    assert "Ollama" in str(caught.value)
    assert get_settings().ollama_host


def test_trace_file_records_observable_steps(tmp_path: Path):
    client = ScriptedClient(
        [
            ModelResponse(
                content="",
                tool_calls=[ToolCall(name="calculate_army_cost", arguments={
                    "faction": "The Empire",
                    "units": [{"unitId": "empire_swordsmen", "quantity": 10}],
                })],
            ),
            _final_empire(),
        ]
    )
    _, trace = _run_builder(client)
    path = write_trace(trace, tmp_path / "army_builder_success.json")
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["task"] == "army_builder"
    assert saved["model"] == "scripted-model"
    assert saved["terminationReason"] == "success"
    assert saved["steps"][0]["toolCalls"][0]["name"] == "calculate_army_cost"
    assert saved["steps"][0]["toolCalls"][0]["result"]["totalPoints"] == 100
    assert saved["finalOutput"]["faction"] == "The Empire"
    assert "think" not in json.dumps(saved).lower() or "thinking" not in saved


def test_deterministic_narration_follows_the_result():
    result = fight(
        army("The Empire", [("empire_swordsmen", 10)]),
        army("Greenskins", [("greenskins_goblins", 1)]),
        None,
    )
    narration = deterministic_narration(result)
    assert narration.source == "deterministic"
    assert "Army A" in narration.summary
    assert "Decisive Victory" in narration.summary
    assert narration.events
    assert narration.tactical_assessment


def test_narrator_falls_back_when_the_model_invents_a_winner():
    result = fight(
        army("The Empire", [("empire_swordsmen", 10)]),
        army("Greenskins", [("greenskins_goblins", 1)]),
        None,
    )
    invented = ModelResponse(
        content=json.dumps(
            {
                "events": [{"round": 1, "text": "Greenskins won a heroic victory."}],
                "summary": "Army B achieved a Decisive Victory.",
                "tacticalAssessment": "The goblins were unstoppable.",
            }
        )
    )
    client = ScriptedClient([invented, invented])
    narration = narrate(result, client)
    assert narration.source == "deterministic"
    assert "Army A" in narration.summary


def test_narrator_accepts_a_grounded_summary():
    result = fight(
        army("The Empire", [("empire_swordsmen", 10)]),
        army("Greenskins", [("greenskins_goblins", 1)]),
        None,
    )
    client = ScriptedClient(
        [
            ModelResponse(
                content=json.dumps(
                    {
                        "events": [{"round": 1, "text": "The Swordsmen destroyed the Goblins."}],
                        "summary": "Army A achieved a Decisive Victory.",
                        "tacticalAssessment": "The Swordsmen outmatched the single Goblin group.",
                    }
                )
            )
        ]
    )
    narration = narrate(result, client)
    assert narration.source == "ai"
    assert narration.events[0].text.startswith("The Swordsmen")


def test_narrator_falls_back_when_ollama_is_down():
    result = fight(
        army("The Empire", [("empire_battle_wizard", 1)]),
        army("High Elves", [("high_elves_mage", 1)]),
        None,
    )
    client = ScriptedClient([OllamaUnavailableError("Ollama is not available.")])
    narration = narrate(result, client)
    assert narration.source == "deterministic"
    assert "draw" in narration.summary.lower()

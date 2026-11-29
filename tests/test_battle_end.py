from decimal import Decimal

from simulation.battle import classify_victory, simulate_battle
from tests.helpers import army, fight


def test_victory_classification_boundaries():
    assert classify_victory(Decimal("100")) == "Decisive Victory"
    assert classify_victory(Decimal("55")) == "Decisive Victory"
    assert classify_victory(Decimal("54.999")) == "Close Victory"
    assert classify_victory(Decimal("20")) == "Close Victory"
    assert classify_victory(Decimal("19.999")) == "Pyrrhic Victory"
    assert classify_victory(Decimal("0")) == "Pyrrhic Victory"


def test_army_a_and_army_b_victories():
    victory = fight(
        army("The Empire", [("empire_swordsmen", 10)]),
        army("Greenskins", [("greenskins_goblins", 1)]),
        rounds=None,
    )
    assert victory.winner == "Army A"
    assert victory.status == "victory"
    assert victory.rounds == 1
    assert victory.victory_classification == "Decisive Victory"
    assert victory.army_a.surviving_value_percentage == Decimal("100")
    assert victory.army_a.units[0].current_health == Decimal("999")

    reverse = fight(
        army("Greenskins", [("greenskins_goblins", 1)]),
        army("The Empire", [("empire_swordsmen", 10)]),
        rounds=None,
    )
    assert reverse.winner == "Army B"
    assert reverse.victory_classification == "Decisive Victory"


def test_mutual_destruction_draw():
    result = fight(
        army("The Empire", [("empire_great_cannon", 1)]),
        army("The Empire", [("empire_great_cannon", 1)]),
        rounds=None,
    )
    assert result.winner == "Draw"
    assert result.status == "draw"
    assert result.termination_reason == "mutual_destruction"
    assert result.rounds == 2
    assert result.victory_classification is None
    assert result.army_a.units[0].current_health == 0
    assert result.army_b.units[0].current_health == 0


def test_stalemate_draw():
    result = fight(
        army("The Empire", [("empire_battle_wizard", 1)]),
        army("High Elves", [("high_elves_mage", 1)]),
        rounds=None,
    )
    assert result.winner == "Draw"
    assert result.termination_reason == "stalemate"
    assert result.rounds == 0
    assert result.victory_classification is None
    assert result.army_a.units[0].current_health == Decimal("80")
    assert result.army_b.units[0].current_health == Decimal("80")


def test_maximum_round_limit_is_inconclusive():
    result = fight(
        army("The Empire", [("empire_swordsmen", 10)]),
        army("The Empire", [("empire_swordsmen", 10)]),
        rounds=1,
    )
    assert result.status == "inconclusive"
    assert result.winner == "Inconclusive"
    assert result.termination_reason == "max_rounds"
    assert result.rounds == 1
    assert result.victory_classification is None
    assert result.army_a.units[0].current_health == Decimal("950")


def test_summoned_units_are_excluded_from_original_army_value():
    result = fight(
        army("Warriors of Chaos", [("chaos_sorcerer", 1)], "summon_warhounds"),
        army("The Empire", [("empire_battle_wizard", 1)], "flame_storm"),
        rounds=1,
    )
    hounds = next(unit for unit in result.army_a.units if unit.unit_id == "chaos_warhounds")
    assert hounds.surviving_count == 4
    assert result.army_a.initial_points == 100
    assert result.army_a.surviving_original_points == 0
    assert result.victory_classification is None


def test_identical_inputs_are_deterministic():
    left = army(
        "The Empire",
        [("empire_swordsmen", 12), ("empire_mortar", 1), ("empire_battle_wizard", 1)],
        "enchant_explosives",
        budget=500,
    )
    right = army("Greenskins", [("greenskins_orc_boyz", 15), ("greenskins_goblin_archers", 10)], budget=500)
    first = simulate_battle(left, right, max_rounds=30)
    second = simulate_battle(left, right, max_rounds=30)
    assert first.model_dump() == second.model_dump()


def test_battle_records_start_and_end():
    result = fight(
        army("The Empire", [("empire_swordsmen", 10)]),
        army("Greenskins", [("greenskins_goblins", 1)]),
        rounds=None,
    )
    kinds = [event.type for event in result.events]
    assert kinds[0] == "battle_started"
    assert kinds[-1] == "battle_ended"
    assert any(event.type == "unit_group_destroyed" for event in result.events)

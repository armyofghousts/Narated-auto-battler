from models.army import Army, ArmyUnit
from simulation.army import army_point_cost, calculate_army_cost, interpret_army, validation_errors
from tests.helpers import army


def test_valid_army_at_and_under_budget():
    exact = army("The Empire", [("empire_swordsmen", 10)], budget=100)
    assert validation_errors(exact) == []
    assert army_point_cost(exact) == 100
    under = army("The Empire", [("empire_swordsmen", 10)], budget=250)
    assert validation_errors(under) == []
    cost = calculate_army_cost(under)
    assert cost["totalPoints"] == 100
    assert cost["maximumBudget"] == 250
    assert cost["remainingPoints"] == 150
    assert cost["budgetExceeded"] is False


def test_mage_with_and_without_spell():
    with_spell = army("The Empire", [("empire_battle_wizard", 1), ("empire_swordsmen", 5)], "glittering_robe", budget=200)
    assert validation_errors(with_spell) == []
    without = army("The Empire", [("empire_battle_wizard", 1)], budget=100)
    assert validation_errors(without) == []


def test_zero_quantity_is_ignored():
    composed = army("The Empire", [("empire_knights", 0), ("empire_swordsmen", 2)], budget=100)
    assert validation_errors(composed) == []
    assert army_point_cost(composed) == 20


def test_budget_exceeded():
    composed = army("The Empire", [("empire_swordsmen", 11)], budget=100)
    errors = validation_errors(composed)
    assert any("exceeds the budget" in error for error in errors)
    assert calculate_army_cost(composed)["budgetExceeded"] is True
    assert calculate_army_cost(composed)["totalPoints"] == 110


def test_invalid_unit_id():
    composed = army("The Empire", [("not_a_unit", 1)], budget=100)
    assert any("Unknown unit id" in error for error in validation_errors(composed))


def test_incorrect_faction():
    composed = army("The Empire", [("greenskins_goblins", 1)], budget=100)
    assert any("belongs to Greenskins" in error for error in validation_errors(composed))


def test_negative_quantity():
    _parsed, errors = interpret_army(
        {"faction": "The Empire", "units": [{"unitId": "empire_swordsmen", "quantity": -3}]},
        budget=100,
    )
    assert any("negative" in error.lower() for error in errors)


def test_non_integer_quantity():
    _parsed, errors = interpret_army(
        {"faction": "The Empire", "units": [{"unitId": "empire_swordsmen", "quantity": 1.5}]},
        budget=100,
    )
    assert any("integer" in error.lower() for error in errors)


def test_multiple_mages():
    composed = army("The Empire", [("empire_battle_wizard", 2)], budget=500)
    assert any("at most one mage" in error for error in validation_errors(composed))


def test_invalid_spell_and_foreign_spell():
    missing = army("The Empire", [("empire_battle_wizard", 1)], "not_a_spell", budget=200)
    assert any("Unknown spell" in error for error in validation_errors(missing))
    foreign = army("The Empire", [("empire_battle_wizard", 1)], "waaagh", budget=200)
    assert any("belongs to Greenskins" in error for error in validation_errors(foreign))


def test_spell_without_a_mage():
    composed = army("The Empire", [("empire_swordsmen", 5)], "flame_storm", budget=100)
    assert any("without a mage" in error for error in validation_errors(composed))


def test_empty_army():
    empty = Army(faction="The Empire", units=[], budget=100)
    assert any("at least one unit" in error for error in validation_errors(empty))
    zeros = army("The Empire", [("empire_swordsmen", 0)], budget=100)
    assert any("at least one unit" in error for error in validation_errors(zeros))


def test_duplicate_unit_rows():
    composed = Army(
        faction="The Empire",
        units=[
            ArmyUnit(unit_id="empire_swordsmen", quantity=2),
            ArmyUnit(unit_id="empire_swordsmen", quantity=2),
        ],
        budget=100,
    )
    assert any("Duplicate unit" in error for error in validation_errors(composed))


def test_unknown_faction():
    composed = army("Skaven", [("empire_swordsmen", 1)], budget=100)
    assert any("Unknown faction" in error for error in validation_errors(composed))

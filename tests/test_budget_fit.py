"""Budget fitting is deterministic and does not call the model."""

from models.agent import ArmyBuildOutput
from models.army import Army

from agent.budget_fit import fit_proposal, minimum_spend, parse_restrictions
from simulation.catalog import get_catalog


def _proposal(units, *, points, spell_id=None, strategy="A proposed army."):
    return ArmyBuildOutput.model_validate(
        {
            "faction": "The Empire",
            "units": [{"unitId": unit_id, "quantity": quantity} for unit_id, quantity in units],
            "spellId": spell_id,
            "totalPoints": points,
            "strategy": strategy,
        }
    )


def test_over_budget_composition_is_scaled_without_dropping_its_unit_types():
    proposal = _proposal(
        [
            ("empire_swordsmen", 10),
            ("empire_spearmen", 10),
            ("empire_crossbowmen", 8),
            ("empire_knights", 6),
            ("empire_demigryph_knights", 4),
            ("empire_mortar", 2),
            ("empire_battle_wizard", 1),
        ],
        points=1290,
        spell_id="glittering_robe",
        strategy="Infantry, knights, mortars, and a wizard.",
    )
    fitted = fit_proposal(proposal, budget=1000, faction="The Empire", user_strategy="")
    assert fitted.errors == []
    assert fitted.army is not None
    assert  minimum_spend(1000) <= fitted.army.total_points <= 1000
    ids = {unit.unit_id for unit in fitted.army.units}
    assert ids == {
        "empire_swordsmen",
        "empire_spearmen",
        "empire_crossbowmen",
        "empire_knights",
        "empire_demigryph_knights",
        "empire_mortar",
        "empire_battle_wizard",
    }
    assert fitted.army.spell_id == "glittering_robe"
    assert "Cost" in fitted.army.strategy
    assert "1290" not in fitted.army.strategy
    for unit in fitted.army.units:
        assert unit.quantity > 0
        assert unit.unit_id in fitted.army.strategy or get_catalog().unit(unit.unit_id).name in fitted.army.strategy


def test_short_army_is_filled_to_the_budget_floor():
    proposal = _proposal([("empire_swordsmen", 2)], points=20, strategy="A line of Swordsmen.")
    fitted = fit_proposal(proposal, budget=1000, faction="The Empire")
    assert fitted.army is not None
    assert minimum_spend(1000) <= fitted.army.total_points <= 1000
    assert any(unit.unit_id == "empire_swordsmen" and unit.quantity > 2 for unit in fitted.army.units)


def test_only_restriction_blocks_extra_unit_types():
    proposal = _proposal(
        [("empire_swordsmen", 4), ("empire_spearmen", 4)],
        points=80,
        strategy="Swordsmen and Spearmen.",
    )
    fitted = fit_proposal(
        proposal,
        budget=200,
        faction="The Empire",
        user_strategy="Use only Swordsmen.",
    )
    assert fitted.army is not None
    assert [(unit.unit_id, unit.quantity) for unit in fitted.army.units] == [("empire_swordsmen", 20)]


def test_forbidden_unit_is_not_added_while_filling():
    proposal = _proposal([("empire_swordsmen", 4)], points=40)
    fitted = fit_proposal(
        proposal,
        budget=200,
        faction="The Empire",
        user_strategy="Do not use Flagellants.",
    )
    assert fitted.army is not None
    assert all(unit.unit_id != "empire_flagellants" for unit in fitted.army.units)
    assert fitted.army.total_points == 200


def test_required_units_are_kept():
    proposal = _proposal([("empire_knights", 2)], points=70, strategy="Knights.")
    fitted = fit_proposal(
        proposal,
        budget=200,
        faction="The Empire",
        user_strategy="Use Swordsmen and Spearmen.",
    )
    assert fitted.army is not None
    ids = {unit.unit_id for unit in fitted.army.units}
    assert {"empire_swordsmen", "empire_spearmen", "empire_knights"} <= ids


def test_unhelpful_spell_and_idle_mage_are_removed():
    proposal = _proposal(
        [("empire_swordsmen", 5), ("empire_battle_wizard", 1)],
        points=150,
        spell_id="enchant_explosives",
        strategy="A wizard buffs the guns.",
    )
    fitted = fit_proposal(proposal, budget=200, faction="The Empire", user_strategy="Use only Swordsmen.")
    assert fitted.army is not None
    assert fitted.army.spell_id is None
    assert all(unit.unit_id != "empire_battle_wizard" for unit in fitted.army.units)
    assert fitted.army.total_points == 200
    assert "Battle Wizard" not in fitted.army.strategy
    assert "Enchant Explosives" not in fitted.army.strategy


def test_artillery_without_a_front_gains_a_screen_and_stays_in_budget():
    proposal = _proposal([("empire_great_cannon", 12)], points=1200, strategy="12 Great Cannon.")
    fitted = fit_proposal(proposal, budget=1000, faction="The Empire")
    assert fitted.army is not None
    assert fitted.army.total_points <= 1000
    assert fitted.army.total_points >= minimum_spend(1000)
    by_id = {unit.unit_id: unit.quantity for unit in fitted.army.units}
    assert by_id["empire_great_cannon"] >= 1
    assert any(get_catalog().unit(unit_id).line == 1 for unit_id in by_id)
    assert "12 Great Cannon" not in fitted.army.strategy


def test_impossible_budget_is_a_hard_error():
    proposal = _proposal([("empire_great_cannon", 1)], points=100)
    # A 100-point cannon cannot be reduced below one model. 50 points cannot buy it,
    # and the exclusive list forbids every cheaper unit.
    fitted = fit_proposal(
        proposal,
        budget=50,
        faction="The Empire",
        user_strategy="Use only Great Cannon.",
    )
    assert fitted.army is None
    assert fitted.errors


def test_hidden_enemy_is_not_required_to_fit():
    enemy = Army.model_validate(
        {
            "faction": "Greenskins",
            "units": [{"unitId": "greenskins_goblins", "quantity": 10}],
            "budget": 200,
        }
    )
    proposal = _proposal([("empire_swordsmen", 4)], points=40)
    hidden = fit_proposal(proposal, budget=200, faction="The Empire", enemy=None)
    visible = fit_proposal(proposal, budget=200, faction="The Empire", enemy=enemy)
    assert hidden.army is not None and visible.army is not None
    assert hidden.army.total_points <= 200
    assert "greenskins" not in hidden.army.strategy


def test_parse_restrictions_ignores_general_advice():
    units = get_catalog().units_for("The Empire")
    parsed = parse_restrictions("Choose an effective army for this faction.", units)
    assert parsed.exclusive is False
    assert parsed.required == set()
    assert parsed.forbidden == set()

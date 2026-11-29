from decimal import Decimal

from simulation.precision import D
from tests.helpers import army, fight, group, state


def _events(result, event_type):
    return [event for event in result.events if event.type == event_type]


def test_flame_storm_tie_break_and_magical_damage_ignores_modifiers():
    tied = fight(
        army("The Empire", [("empire_battle_wizard", 1)], "flame_storm"),
        army("The Empire", [("empire_swordsmen", 8), ("empire_crossbowmen", 10)]),
    )
    assert state(tied, "B", "empire_swordsmen").current_health == Decimal("550")
    assert state(tied, "B", "empire_crossbowmen").current_health == Decimal("800")

    ignored = fight(
        army("The Empire", [("empire_battle_wizard", 1)], "flame_storm"),
        army("Warriors of Chaos", [("chaos_warriors", 10), ("chaos_sorcerer", 1)], "curse_of_the_leper"),
    )
    assert state(ignored, "B", "chaos_warriors").current_health == Decimal("1250")
    assert state(ignored, "B", "chaos_sorcerer").current_health == Decimal("100")


def test_spell_still_resolves_on_the_round_the_mage_dies_and_then_stops():
    result = fight(
        army("The Empire", [("empire_swordsmen", 20), ("empire_battle_wizard", 1)], "flame_storm"),
        army("High Elves", [("high_elves_great_eagle", 2)]),
        rounds=2,
    )
    assert state(result, "A", "empire_battle_wizard").surviving_count == 0
    assert state(result, "B", "high_elves_great_eagle").current_health != Decimal("500")
    magic = _events(result, "magical_damage_dealt")
    assert [event.round_number for event in magic] == [1]
    assert magic[0].data["damage"] == 250
    assert _events(result, "mage_killed")
    assert _events(result, "spell_deactivated")


def test_glittering_robe_enchant_explosives_and_shield_of_saphery():
    robe = fight(
        army("The Empire", [("empire_crossbowmen", 10)]),
        army("The Empire", [("empire_swordsmen", 10), ("empire_battle_wizard", 1)], "glittering_robe"),
    )
    assert state(robe, "B", "empire_swordsmen").current_health == Decimal("980")

    explosives = fight(
        army("The Empire", [("empire_mortar", 1), ("empire_battle_wizard", 1)], "enchant_explosives"),
        army("The Empire", [("empire_swordsmen", 10)]),
    )
    assert state(explosives, "B", "empire_swordsmen").current_health == Decimal("928.5")

    shield = fight(
        army("The Empire", [("empire_swordsmen", 10)]),
        army("High Elves", [("high_elves_spearmen", 10), ("high_elves_mage", 1)], "shield_of_saphery"),
    )
    assert state(shield, "B", "high_elves_spearmen").current_health == Decimal("992")


def test_favorable_winds_follow_the_sea_guard_role():
    winds = fight(
        army(
            "High Elves",
            [("high_elves_spearmen", 10), ("high_elves_lothern_sea_guard", 10), ("high_elves_mage", 1)],
            "favorable_winds",
        ),
        army("The Empire", [("empire_knights", 10)]),
    )
    assert state(winds, "A", "high_elves_lothern_sea_guard").current_line == 2
    assert state(winds, "B", "empire_knights").current_health == Decimal("1458.75")

    front = fight(
        army("High Elves", [("high_elves_lothern_sea_guard", 10), ("high_elves_mage", 1)], "favorable_winds"),
        army("The Empire", [("empire_knights", 10)]),
    )
    assert state(front, "A", "high_elves_lothern_sea_guard").current_line == 1
    assert state(front, "B", "empire_knights").current_health == Decimal("1462.5")


def test_healing_roots_resurrects_inside_a_group_and_respects_limits():
    battle = fight(
        army("High Elves", [("high_elves_spearmen", 10), ("high_elves_mage", 1)], "healing_roots"),
        army("The Empire", [("empire_handgunners", 30)]),
        rounds=2,
    )
    assert state(battle, "A", "high_elves_spearmen").current_health == Decimal("794.5")
    restored = _events(battle, "units_resurrected")
    assert len(restored) == 1
    assert restored[0].round_number == 2
    assert restored[0].data["quantity"] == 1

    swords = group("empire_swordsmen", 10)
    swords.apply_damage(D(50))
    swords.apply_heal(D(60))
    assert swords.total_health == D(1000)

    swords.apply_damage(D(1000))
    assert swords.apply_heal(D(60)) == 0
    assert swords.total_health == 0

    destroyed = fight(
        army("High Elves", [("high_elves_spearmen", 1), ("high_elves_mage", 1)], "healing_roots"),
        army("The Empire", [("empire_handgunners", 25)]),
        rounds=2,
    )
    assert state(destroyed, "A", "high_elves_spearmen").current_health == 0
    assert _events(destroyed, "units_resurrected") == []


def test_bloodlust_curse_waaagh_and_gorkll_fix_it():
    bloodlust = fight(
        army("Warriors of Chaos", [("chaos_marauders", 10), ("chaos_sorcerer", 1)], "bloodlust"),
        army("The Empire", [("empire_swordsmen", 10)]),
    )
    assert state(bloodlust, "B", "empire_swordsmen").current_health == Decimal("865")

    curse = fight(
        army("Warriors of Chaos", [("chaos_marauders", 10), ("chaos_sorcerer", 1)], "curse_of_the_leper"),
        army("The Empire", [("empire_swordsmen", 10)]),
    )
    assert state(curse, "A", "chaos_marauders").current_health == Decimal("920")
    assert state(curse, "B", "empire_swordsmen").current_health == Decimal("900")

    waaagh = fight(
        army("Greenskins", [("greenskins_orc_boyz", 10), ("greenskins_orc_shaman", 1)], "waaagh"),
        army("The Empire", [("empire_swordsmen", 10)]),
    )
    assert state(waaagh, "B", "empire_swordsmen").current_health == Decimal("844")

    gork = fight(
        army("Greenskins", [("greenskins_orc_boyz", 10), ("greenskins_orc_shaman", 1)], "gorkll_fix_it"),
        army("The Empire", [("empire_swordsmen", 10)]),
    )
    assert state(gork, "B", "empire_swordsmen").current_health == Decimal("850")


def test_foot_of_gork_tie_break():
    result = fight(
        army("Greenskins", [("greenskins_orc_shaman", 1)], "foot_of_gork"),
        army("The Empire", [("empire_swordsmen", 10), ("empire_spearmen", 10)]),
    )
    assert state(result, "B", "empire_spearmen").current_health == Decimal("700")
    assert state(result, "B", "empire_swordsmen").current_health == Decimal("1000")
    magic = _events(result, "magical_damage_dealt")[0]
    assert magic.data["unitIds"] == ["empire_spearmen"]
    assert magic.data["damage"] == 300


def test_warhound_summoning_and_original_army_value():
    opening = fight(
        army("Warriors of Chaos", [("chaos_sorcerer", 1)], "summon_warhounds"),
        army("The Empire", [("empire_battle_wizard", 1)], "flame_storm"),
    )
    hounds = state(opening, "A", "chaos_warhounds")
    assert hounds.current_health == Decimal("150")
    assert hounds.surviving_count == 4
    assert hounds.surviving_original_count == 0
    assert hounds.summoned_count == 4
    assert state(opening, "A", "chaos_sorcerer").surviving_count == 0
    assert state(opening, "B", "empire_battle_wizard").current_health == Decimal("30")
    assert opening.army_a.initial_points == 100
    assert opening.army_a.surviving_original_points == 0

    finished = fight(
        army("Warriors of Chaos", [("chaos_sorcerer", 1)], "summon_warhounds"),
        army("The Empire", [("empire_battle_wizard", 1)], "flame_storm"),
        rounds=None,
    )
    assert finished.winner == "Army B"
    assert finished.rounds == 2
    assert finished.victory_classification == "Decisive Victory"
    assert [event.round_number for event in _events(finished, "units_summoned")] == [1]
    assert state(finished, "B", "empire_battle_wizard").current_health == Decimal("10")
    assert finished.army_a.surviving_original_points == 0


def test_summoned_warhounds_absorb_damage_before_purchased_hounds():
    hounds = group("chaos_warhounds", 10)
    hounds.summoned_health = D(400)
    hounds.summoned_total = 10
    hounds.apply_damage(D(500))
    assert hounds.summoned_health == 0
    assert hounds.purchased_health == D(300)
    assert hounds.original_surviving_count == 8
    assert hounds.current_count == 8


def test_regeneration_does_not_resurrect():
    wounded = fight(
        army("High Elves", [("high_elves_swordmasters", 10)]),
        army("Greenskins", [("greenskins_trolls", 1)]),
    )
    trolls = state(wounded, "B", "greenskins_trolls")
    assert trolls.current_health == Decimal("175")
    assert trolls.surviving_count == 1

    destroyed = fight(
        army("High Elves", [("high_elves_swordmasters", 20)]),
        army("Greenskins", [("greenskins_trolls", 1)]),
    )
    assert state(destroyed, "B", "greenskins_trolls").current_health == 0
    assert state(destroyed, "B", "greenskins_trolls").surviving_count == 0


def test_phoenix_rebirth_excess_damage_and_permanent_death():
    one = fight(
        army("The Empire", [("empire_great_cannon", 8)]),
        army("High Elves", [("high_elves_flamespyre_phoenix", 1)]),
    )
    assert state(one, "B", "high_elves_flamespyre_phoenix").current_health == Decimal("200")
    assert _events(one, "phoenix_revived")[0].data["count"] == 1

    several = fight(
        army("The Empire", [("empire_great_cannon", 8)]),
        army("High Elves", [("high_elves_flamespyre_phoenix", 2)]),
    )
    phoenixes = state(several, "B", "high_elves_flamespyre_phoenix")
    assert phoenixes.current_health == Decimal("600")
    assert phoenixes.surviving_count == 2
    assert _events(several, "phoenix_revived")[0].data["count"] == 1

    overkill = fight(
        army("The Empire", [("empire_great_cannon", 11)]),
        army("High Elves", [("high_elves_flamespyre_phoenix", 1)]),
    )
    assert state(overkill, "B", "high_elves_flamespyre_phoenix").current_health == 0
    assert _events(overkill, "phoenix_revived")
    assert _events(overkill, "unit_group_destroyed")

    phoenix = group("high_elves_flamespyre_phoenix", 1)
    first = phoenix.apply_damage(D(500))
    assert first.revived == 1
    assert phoenix.total_health == D(300)
    assert phoenix.unused_health == 0
    phoenix.apply_damage(D(300))
    assert phoenix.total_health == 0


def test_healing_does_not_restore_a_consumed_rebirth_charge():
    phoenix = group("high_elves_flamespyre_phoenix", 1)
    phoenix.apply_damage(D(500))
    phoenix.apply_heal(D(60))
    assert phoenix.unused_health == 0
    assert phoenix.consumed_health == D(360)
    phoenix.apply_damage(D(400))
    assert phoenix.total_health == 0

    battle = fight(
        army("The Empire", [("empire_great_cannon", 8)]),
        army("High Elves", [("high_elves_flamespyre_phoenix", 1), ("high_elves_mage", 1)], "healing_roots"),
        rounds=2,
    )
    assert state(battle, "B", "high_elves_flamespyre_phoenix").current_health == 0
    assert [event.round_number for event in _events(battle, "phoenix_revived")] == [1]
    assert state(battle, "B", "high_elves_mage").surviving_count == 1

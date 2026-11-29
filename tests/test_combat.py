"""Damage, modifiers, targeting, and casualties.

Expected health values were calculated from the written formula and checked
against an independent run of the simulator before these assertions were fixed.
"""

from decimal import Decimal

from simulation.damage import calculate_normal_damage
from simulation.precision import D
from simulation.targeting import attack_allocations, combat_role, flanking_active, has_target
from tests.helpers import army, fight, group, state


def test_spec_damage_example_and_zero_attack():
    assert calculate_normal_damage(15, 10, 30, Decimal("0.4"), Decimal(1)) == Decimal("60")
    assert calculate_normal_damage(0, 5, 10, Decimal(1), Decimal(1)) == 0


def test_minimum_base_damage_is_applied_before_modifiers():
    mirror = fight(
        army("The Empire", [("empire_spearmen", 10)]),
        army("The Empire", [("empire_spearmen", 10)]),
    )
    assert state(mirror, "A", "empire_spearmen").current_health == Decimal("990")

    guarded = fight(
        army("The Empire", [("empire_spearmen", 10)]),
        army("High Elves", [("high_elves_phoenix_guard", 10)]),
    )
    # base 1, then armored 0.5, so 5 damage rather than a minimum applied afterward
    assert state(guarded, "B", "high_elves_phoenix_guard").current_health == Decimal("1495")


def test_shared_health_partial_damage_and_casualties():
    swords = group("empire_swordsmen", 20)
    swords.apply_damage(D(250))
    assert swords.total_health == D(1750)
    assert swords.current_count == 18

    result = fight(
        army("The Empire", [("empire_battle_wizard", 1)], "flame_storm"),
        army("The Empire", [("empire_swordsmen", 20)]),
    )
    wounded = state(result, "B", "empire_swordsmen")
    assert wounded.current_health == Decimal("1750")
    assert wounded.surviving_count == 18


def test_partial_damage_is_preserved_between_rounds():
    result = fight(
        army("The Empire", [("empire_swordsmen", 10)]),
        army("The Empire", [("empire_swordsmen", 10)]),
        rounds=2,
    )
    swords = state(result, "A", "empire_swordsmen")
    assert swords.current_health == Decimal("900")
    assert swords.surviving_count == 9


def test_simultaneous_attacks_use_the_pre_damage_count():
    result = fight(
        army("The Empire", [("empire_flagellants", 10)]),
        army("The Empire", [("empire_swordsmen", 10)]),
    )
    assert state(result, "A", "empire_flagellants").current_health == Decimal("880")
    assert state(result, "B", "empire_swordsmen").current_health == Decimal("820")


def test_health_based_target_distribution():
    result = fight(
        army("The Empire", [("empire_swordsmen", 30)]),
        army("The Empire", [("empire_swordsmen", 20), ("empire_spearmen", 10)]),
    )
    assert state(result, "B", "empire_swordsmen").current_health == Decimal("1900")
    assert state(result, "B", "empire_spearmen").current_health == Decimal("970")


def test_distribution_follows_health_rather_than_model_count():
    result = fight(
        army("The Empire", [("empire_swordsmen", 10)]),
        army("The Empire", [("empire_knights", 2), ("empire_swordsmen", 2)]),
    )
    assert state(result, "B", "empire_knights").current_health == Decimal("297.75")
    assert state(result, "B", "empire_swordsmen").current_health == Decimal("180")


def test_modifier_multiplication_shield_armor_and_armor_piercing():
    shielded = fight(
        army("The Empire", [("empire_crossbowmen", 10)]),
        army("The Empire", [("empire_swordsmen", 10)]),
    )
    assert state(shielded, "B", "empire_swordsmen").current_health == Decimal("960")

    both = fight(
        army("The Empire", [("empire_crossbowmen", 10)]),
        army("The Empire", [("empire_swordsmen", 10), ("empire_battle_wizard", 1)], "glittering_robe"),
    )
    assert state(both, "B", "empire_swordsmen").current_health == Decimal("980")

    piercing = fight(
        army("The Empire", [("empire_handgunners", 10)]),
        army("The Empire", [("empire_swordsmen", 10), ("empire_battle_wizard", 1)], "glittering_robe"),
    )
    assert state(piercing, "B", "empire_swordsmen").current_health == Decimal("925")


def test_sword_penalty_spear_bonus_and_plain_monster_damage():
    sword = fight(
        army("The Empire", [("empire_swordsmen", 10)]),
        army("The Empire", [("empire_knights", 10)]),
    )
    assert state(sword, "B", "empire_knights").current_health == Decimal("1496.25")

    spear = fight(
        army("The Empire", [("empire_spearmen", 10)]),
        army("The Empire", [("empire_knights", 10)]),
    )
    assert state(spear, "B", "empire_knights").current_health == Decimal("1492.5")

    eagle = fight(
        army("High Elves", [("high_elves_great_eagle", 1)]),
        army("The Empire", [("empire_swordsmen", 1)]),
    )
    assert state(eagle, "B", "empire_swordsmen").current_health == Decimal("45")


def test_fanaticism_requires_another_living_unit_type_in_the_same_line():
    alone = fight(
        army("The Empire", [("empire_flagellants", 10)]),
        army("The Empire", [("empire_spearmen", 10)]),
    )
    assert state(alone, "B", "empire_spearmen").current_health == Decimal("840")

    supported = fight(
        army("The Empire", [("empire_flagellants", 10), ("empire_swordsmen", 10)]),
        army("The Empire", [("empire_spearmen", 10)]),
    )
    assert state(supported, "B", "empire_spearmen").current_health == Decimal("770")


def test_infantry_and_ranged_target_the_front_line_only():
    melee = fight(
        army("The Empire", [("empire_swordsmen", 10)]),
        army("The Empire", [("empire_swordsmen", 10), ("empire_crossbowmen", 10)]),
    )
    assert state(melee, "B", "empire_crossbowmen").current_health == Decimal("800")
    assert state(melee, "B", "empire_swordsmen").current_health == Decimal("950")

    ranged = fight(
        army("The Empire", [("empire_crossbowmen", 10)]),
        army("The Empire", [("empire_swordsmen", 10)]),
    )
    # Crossbowmen advance into line 1 and still deal ranged damage, so shields apply.
    assert state(ranged, "A", "empire_crossbowmen").current_line == 1
    assert state(ranged, "B", "empire_swordsmen").current_health == Decimal("960")


def test_melee_behind_the_front_line_does_not_attack():
    spears = group("empire_spearmen", 10)
    spears.current_line = 2
    enemy = [group("empire_swordsmen", 10)]
    assert combat_role(spears) == "melee"
    assert has_target(spears, enemy) is False
    assert attack_allocations(spears, enemy, False, D("0.5")) == []


def test_cavalry_flanking_rules():
    active = fight(
        army("The Empire", [("empire_knights", 10)]),
        army("The Empire", [("empire_swordsmen", 4), ("empire_crossbowmen", 4)]),
    )
    assert state(active, "B", "empire_swordsmen").current_health == Decimal("275")
    assert state(active, "B", "empire_crossbowmen").current_health == Decimal("170")
    assert any(event.type == "cavalry_flanking_activated" for event in active.events)

    inactive = fight(
        army("The Empire", [("empire_knights", 10)]),
        army("The Empire", [("empire_swordsmen", 20), ("empire_crossbowmen", 4)]),
    )
    assert state(inactive, "B", "empire_swordsmen").current_health == Decimal("1750")
    assert state(inactive, "B", "empire_crossbowmen").current_health == Decimal("320")
    assert not any(event.type == "cavalry_flanking_activated" for event in inactive.events)

    empty_rear = fight(
        army("The Empire", [("empire_knights", 10)]),
        army("The Empire", [("empire_swordsmen", 4)]),
    )
    assert state(empty_rear, "B", "empire_swordsmen").current_health == Decimal("150")
    flank = next(event for event in empty_rear.events if event.type == "cavalry_flanking_activated")
    assert flank.data["line2Empty"] is True


def test_flanking_condition_uses_model_counts():
    own = [group("empire_knights", 10)]
    even = [group("empire_swordsmen", 20)]
    fewer = [group("empire_swordsmen", 19)]
    assert flanking_active(own, even) is False
    assert flanking_active(own, fewer) is True


def test_artillery_targets_lines_one_and_two_only():
    result = fight(
        army("The Empire", [("empire_great_cannon", 1)]),
        army("The Empire", [("empire_swordsmen", 10), ("empire_crossbowmen", 10), ("empire_battle_wizard", 1)]),
    )
    assert state(result, "B", "empire_swordsmen").current_health == Decimal("950")
    assert state(result, "B", "empire_crossbowmen").current_health == Decimal("757.77777778")
    assert state(result, "B", "empire_battle_wizard").current_health == Decimal("80")


def test_flying_targets_and_fallback():
    rear = fight(
        army("High Elves", [("high_elves_great_eagle", 1)]),
        army("The Empire", [("empire_swordsmen", 10), ("empire_crossbowmen", 10), ("empire_battle_wizard", 1)]),
    )
    assert state(rear, "B", "empire_swordsmen").current_health == Decimal("1000")
    assert state(rear, "B", "empire_crossbowmen").current_health == Decimal("745.45454545")
    assert state(rear, "B", "empire_battle_wizard").current_health == Decimal("74.54545455")

    fallback = fight(
        army("High Elves", [("high_elves_great_eagle", 1)]),
        army("The Empire", [("empire_swordsmen", 1)]),
    )
    assert state(fallback, "B", "empire_swordsmen").current_health == Decimal("45")


def test_lothern_sea_guard_switches_role_with_its_line():
    front = fight(
        army("High Elves", [("high_elves_lothern_sea_guard", 10)]),
        army("The Empire", [("empire_knights", 10)]),
    )
    assert state(front, "A", "high_elves_lothern_sea_guard").current_line == 1
    assert state(front, "B", "empire_knights").current_health == Decimal("1462.5")

    back = fight(
        army("High Elves", [("high_elves_spearmen", 10), ("high_elves_lothern_sea_guard", 10)]),
        army("The Empire", [("empire_knights", 10)]),
    )
    sea_guard = state(back, "A", "high_elves_lothern_sea_guard")
    assert sea_guard.current_line == 2
    rear_guard = group("high_elves_lothern_sea_guard", 10)
    front_guard = group("high_elves_lothern_sea_guard", 10)
    front_guard.current_line = 1
    assert combat_role(rear_guard) == "ranged"
    assert combat_role(front_guard) == "spear_melee"
    assert state(back, "B", "empire_knights").current_health == Decimal("1467.5")


def test_automatic_line_advancement():
    result = fight(
        army("The Empire", [("empire_swordsmen", 1), ("empire_crossbowmen", 5)]),
        army("The Empire", [("empire_handgunners", 20)]),
    )
    assert state(result, "A", "empire_swordsmen").surviving_count == 0
    assert state(result, "A", "empire_crossbowmen").current_line == 1
    assert any(
        event.type == "battle_lines_advanced" and event.army == "Army A" and event.round_number == 1
        for event in result.events
    )

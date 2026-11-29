from decimal import Decimal

from simulation.catalog import get_catalog

EXPECTED = {
    "The Empire": [
        ("empire_swordsmen", "Swordsmen", 10, 15, 10, 100, 1, ["sword_infantry", "shielded"]),
        ("empire_spearmen", "Spearmen", 10, 12, 12, 100, 1, ["spear_infantry"]),
        ("empire_flagellants", "Flagellants", 15, 28, 3, 100, 1, ["sword_infantry", "fanaticism"]),
        ("empire_crossbowmen", "Crossbowmen", 12, 18, 5, 80, 2, ["ranged_infantry"]),
        ("empire_handgunners", "Handgunners", 18, 25, 5, 80, 2, ["ranged_infantry", "armor_piercing"]),
        ("empire_knights", "Empire Knights", 35, 35, 20, 150, 1, ["cavalry", "armored"]),
        ("empire_demigryph_knights", "Demigryph Knights", 80, 60, 30, 250, 1, ["cavalry", "armored", "armor_piercing"]),
        ("empire_great_cannon", "Great Cannon", 100, 100, 5, 120, 3, ["artillery", "armor_piercing"]),
        ("empire_mortar", "Mortar", 75, 65, 5, 100, 3, ["artillery"]),
        ("empire_battle_wizard", "Battle Wizard", 100, 0, 5, 80, 3, ["mage"]),
    ],
    "High Elves": [
        ("high_elves_spearmen", "Spearmen", 15, 16, 16, 100, 1, ["spear_infantry", "shielded"]),
        ("high_elves_archers", "Archers", 15, 22, 5, 80, 2, ["ranged_infantry"]),
        ("high_elves_lothern_sea_guard", "Lothern Sea Guard", 25, 25, 15, 100, 2, ["spear_infantry", "ranged_infantry"]),
        ("high_elves_swordmasters", "Swordmasters of Hoeth", 35, 45, 20, 120, 1, ["sword_infantry", "armored", "armor_piercing"]),
        ("high_elves_phoenix_guard", "Phoenix Guard", 40, 30, 30, 150, 1, ["spear_infantry", "armored"]),
        ("high_elves_silver_helms", "Silver Helms", 40, 40, 25, 150, 1, ["cavalry", "armored", "shielded"]),
        ("high_elves_great_eagle", "Great Eagle", 100, 65, 15, 250, 1, ["monster", "flying"]),
        ("high_elves_flamespyre_phoenix", "Flamespyre Phoenix", 250, 100, 25, 400, 1, ["monster", "flying", "flame_rebirth"]),
        ("high_elves_eagle_claw_bolt_thrower", "Eagle Claw Bolt Thrower", 90, 85, 5, 100, 3, ["artillery", "armor_piercing"]),
        ("high_elves_mage", "High Elf Mage", 100, 0, 5, 80, 3, ["mage"]),
    ],
    "Warriors of Chaos": [
        ("chaos_marauders", "Chaos Marauders", 10, 20, 5, 100, 1, ["sword_infantry"]),
        ("chaos_warriors", "Chaos Warriors", 30, 35, 25, 150, 1, ["sword_infantry", "armored", "shielded"]),
        ("chaos_forsaken", "Forsaken", 35, 50, 10, 150, 1, ["sword_infantry", "fanaticism"]),
        ("chaos_chosen", "Chosen", 60, 60, 35, 200, 1, ["sword_infantry", "armored", "armor_piercing"]),
        ("chaos_warhounds", "Chaos Warhounds", 5, 10, 3, 40, 1, ["cavalry"]),
        ("chaos_knights", "Chaos Knights", 65, 60, 30, 200, 1, ["cavalry", "armored", "shielded"]),
        ("chaos_trolls", "Chaos Trolls", 80, 65, 15, 350, 1, ["monster", "regeneration"]),
        ("chaos_manticore", "Manticore", 150, 110, 25, 450, 1, ["monster", "flying"]),
        ("chaos_hellcannon", "Hellcannon", 120, 130, 15, 200, 3, ["artillery", "armor_piercing"]),
        ("chaos_sorcerer", "Chaos Sorcerer", 100, 0, 10, 100, 3, ["mage"]),
    ],
    "Greenskins": [
        ("greenskins_goblins", "Goblins", 5, 8, 5, 60, 1, ["spear_infantry", "shielded"]),
        ("greenskins_orc_boyz", "Orc Boyz", 12, 22, 10, 110, 1, ["sword_infantry", "shielded"]),
        ("greenskins_orc_big_uns", "Orc Big 'Uns", 25, 38, 15, 150, 1, ["sword_infantry"]),
        ("greenskins_black_orcs", "Black Orcs", 45, 50, 30, 180, 1, ["sword_infantry", "armored", "armor_piercing"]),
        ("greenskins_goblin_archers", "Goblin Archers", 8, 12, 3, 60, 2, ["ranged_infantry"]),
        ("greenskins_goblin_wolf_riders", "Goblin Wolf Riders", 15, 18, 5, 80, 1, ["cavalry"]),
        ("greenskins_orc_boar_boyz", "Orc Boar Boyz", 35, 40, 15, 150, 1, ["cavalry", "shielded"]),
        ("greenskins_trolls", "Trolls", 80, 65, 15, 350, 1, ["monster", "regeneration"]),
        ("greenskins_giant", "Giant", 250, 160, 20, 800, 1, ["monster", "armor_piercing"]),
        ("greenskins_orc_shaman", "Orc Shaman", 100, 0, 5, 100, 3, ["mage"]),
    ],
}

SPELLS = {
    "flame_storm": "The Empire",
    "glittering_robe": "The Empire",
    "enchant_explosives": "The Empire",
    "shield_of_saphery": "High Elves",
    "favorable_winds": "High Elves",
    "healing_roots": "High Elves",
    "bloodlust": "Warriors of Chaos",
    "summon_warhounds": "Warriors of Chaos",
    "curse_of_the_leper": "Warriors of Chaos",
    "waaagh": "Greenskins",
    "foot_of_gork": "Greenskins",
    "gorkll_fix_it": "Greenskins",
}


def test_roster_matches_specification():
    catalog = get_catalog()
    assert catalog.factions == list(EXPECTED)
    assert len(catalog.units) == 40
    for faction, rows in EXPECTED.items():
        loaded = catalog.units_for(faction)
        assert len(loaded) == 10
        for unit, row in zip(loaded, rows):
            unit_id, name, cost, attack, defense, health, line, types = row
            assert unit.id == unit_id
            assert unit.name == name
            assert unit.cost == cost
            assert unit.attack == attack
            assert unit.defense == defense
            assert unit.health == health
            assert unit.line == line
            assert unit.types == types
            assert unit.image is None
    assert len(catalog.spells) == 12
    for spell_id, faction in SPELLS.items():
        spell = catalog.spell(spell_id)
        assert spell is not None
        assert spell.faction == faction
    assert len(catalog.spells_for("The Empire")) == 3


def test_modifier_values_match_specification():
    rules = get_catalog().rules
    assert rules.minimum_base == 1
    assert rules.sword_vs == Decimal("0.75")
    assert rules.spear_vs == Decimal("1.5")
    assert rules.shielded == Decimal("0.5")
    assert rules.armored == Decimal("0.5")
    assert rules.fanaticism == Decimal("1.25")
    assert rules.regeneration == 50
    assert rules.flank_share == Decimal("0.5")

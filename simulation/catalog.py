"""Load and cache static game data."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from models.spell import SpellDef
from models.unit import UnitDef
from simulation.precision import D

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def load_json(path: Path) -> object:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle, parse_float=Decimal)


@dataclass(frozen=True)
class ModifierRules:
    minimum_base: Decimal
    sword_vs: Decimal
    spear_vs: Decimal
    shielded: Decimal
    armored: Decimal
    fanaticism: Decimal
    regeneration: Decimal
    flank_share: Decimal


class Catalog:
    def __init__(self, units: list[UnitDef], spells: list[SpellDef], modifiers: dict) -> None:
        self.units_by_id = {unit.id: unit for unit in units}
        self.spells_by_id = {spell.id: spell for spell in spells}
        self.modifiers = modifiers
        self.factions = list(dict.fromkeys(unit.faction for unit in units))
        values = modifiers["values"]
        self.rules = ModifierRules(
            minimum_base=D(modifiers["minimumBaseDamage"]),
            sword_vs=D(values["swordInfantryVersusCavalryOrMonster"]),
            spear_vs=D(values["spearInfantryVersusCavalryOrMonster"]),
            shielded=D(values["shieldedIncomingRangedInfantry"]),
            armored=D(values["armoredIncomingNormal"]),
            fanaticism=D(values["fanaticismDamage"]),
            regeneration=D(values["regenerationPerGroup"]),
            flank_share=D(values["cavalryFlankShare"]),
        )
        self._validate()

    def _validate(self) -> None:
        if len(self.units_by_id) != len(self.units):
            raise RuntimeError("Unit ids must be unique.")
        if len(self.spells_by_id) != len(self.spells):
            raise RuntimeError("Spell ids must be unique.")
        for spell in self.spells:
            if spell.faction not in self.factions:
                raise RuntimeError(f"Spell {spell.id} uses unknown faction {spell.faction}.")
            if "type" not in spell.effect:
                raise RuntimeError(f"Spell {spell.id} is missing an effect type.")

    @classmethod
    def load(cls, data_dir: Path | None = None) -> Catalog:
        root = data_dir or DATA_DIR
        raw_units = load_json(root / "units.json")
        raw_spells = load_json(root / "spells.json")
        modifiers = load_json(root / "combat_modifiers.json")
        units = [UnitDef.model_validate(item) for item in raw_units]
        spells = [SpellDef.model_validate(item) for item in raw_spells]
        return cls(units, spells, modifiers)

    @property
    def units(self) -> list[UnitDef]:
        return list(self.units_by_id.values())

    @property
    def spells(self) -> list[SpellDef]:
        return list(self.spells_by_id.values())

    def unit(self, unit_id: str) -> UnitDef | None:
        return self.units_by_id.get(unit_id)

    def spell(self, spell_id: str) -> SpellDef | None:
        return self.spells_by_id.get(spell_id)

    def units_for(self, faction: str) -> list[UnitDef]:
        return [unit for unit in self.units if unit.faction == faction]

    def spells_for(self, faction: str) -> list[SpellDef]:
        return [spell for spell in self.spells if spell.faction == faction]


_CATALOG: Catalog | None = None


def get_catalog() -> Catalog:
    global _CATALOG
    if _CATALOG is None:
        _CATALOG = Catalog.load()
    return _CATALOG


def reset_catalog() -> None:
    global _CATALOG
    _CATALOG = None

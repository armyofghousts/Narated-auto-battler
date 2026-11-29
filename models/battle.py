from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

BattleWinner = Literal["Army A", "Army B", "Draw", "Inconclusive"]
BattleStatus = Literal["victory", "draw", "inconclusive"]


class UnitBattleState(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    unit_id: str = Field(alias="unitId")
    name: str
    initial_count: int = Field(alias="initialCount")
    surviving_count: int = Field(alias="survivingCount")
    surviving_original_count: int = Field(alias="survivingOriginalCount")
    summoned_count: int = Field(alias="summonedCount")
    casualties: int
    current_health: Decimal = Field(alias="currentHealth")
    max_health: Decimal = Field(alias="maxHealth")
    current_line: int | None = Field(alias="currentLine")


class ArmySummary(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str
    faction: str
    spell_id: str | None = Field(alias="spellId")
    initial_points: int = Field(alias="initialPoints")
    surviving_original_points: int = Field(alias="survivingOriginalPoints")
    surviving_value_percentage: Decimal = Field(alias="survivingValuePercentage")
    units: list[UnitBattleState]


class BattleEvent(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    round_number: int = Field(alias="round")
    type: str
    army: str | None = None
    unit_id: str | None = Field(default=None, alias="unitId")
    message: str
    data: dict[str, Any] = Field(default_factory=dict)


class RoundDamage(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    round_number: int = Field(alias="round")
    army_a: Decimal = Field(alias="armyA")
    army_b: Decimal = Field(alias="armyB")


class RoundUnit(BaseModel):
    """One unit group at the end of a completed round."""

    model_config = ConfigDict(populate_by_name=True)

    army: str
    unit_id: str = Field(alias="unitId")
    name: str
    surviving_count: int = Field(alias="survivingCount")
    casualties: int
    current_health: Decimal = Field(alias="currentHealth")
    current_line: int | None = Field(alias="currentLine")


class RoundRecord(BaseModel):
    """Authoritative snapshot of one completed round. Numbers come from the simulator."""

    model_config = ConfigDict(populate_by_name=True)

    round_number: int = Field(alias="round")
    damage_dealt_a: Decimal = Field(alias="damageDealtByA")
    damage_received_a: Decimal = Field(alias="damageReceivedByA")
    damage_dealt_b: Decimal = Field(alias="damageDealtByB")
    damage_received_b: Decimal = Field(alias="damageReceivedByB")
    health_a: Decimal = Field(alias="remainingHealthA")
    health_b: Decimal = Field(alias="remainingHealthB")
    starting_health_a: Decimal = Field(alias="startingHealthA")
    starting_health_b: Decimal = Field(alias="startingHealthB")
    soldiers_a: int = Field(alias="soldiersA")
    soldiers_b: int = Field(alias="soldiersB")
    units: list[RoundUnit]
    active_spells: list[str] = Field(default_factory=list, alias="activeSpells")
    special_abilities: list[str] = Field(default_factory=list, alias="specialAbilities")
    destroyed_groups: list[str] = Field(default_factory=list, alias="destroyedGroups")
    line_changes: list[str] = Field(default_factory=list, alias="lineChanges")
    text: str


class BattleResult(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    winner: BattleWinner
    status: BattleStatus
    victory_classification: str | None = Field(alias="victoryClassification")
    rounds: int
    termination_reason: str = Field(alias="terminationReason")
    army_a: ArmySummary = Field(alias="armyA")
    army_b: ArmySummary = Field(alias="armyB")
    events: list[BattleEvent]
    damage_timeline: list[RoundDamage] = Field(alias="damageTimeline")
    round_records: list[RoundRecord] = Field(default_factory=list, alias="roundRecords")

    def summary_for(self, side: str) -> ArmySummary:
        if side == "Army A":
            return self.army_a
        if side == "Army B":
            return self.army_b
        raise KeyError(side)

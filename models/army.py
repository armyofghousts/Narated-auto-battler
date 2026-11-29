from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ArmyUnit(BaseModel):
    """One purchased unit entry. Quantities are strict integers."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True, strict=True)

    unit_id: str = Field(alias="unitId", min_length=1)
    quantity: int

    @field_validator("quantity")
    @classmethod
    def non_negative(cls, value: int) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("Quantity must be an integer.")
        if value < 0:
            raise ValueError("Quantity cannot be negative.")
        return value


class Army(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    faction: str
    units: list[ArmyUnit]
    spell_id: str | None = Field(default=None, alias="spellId")
    budget: int = Field(gt=0)
    name: str = "Army"

    @field_validator("spell_id", mode="before")
    @classmethod
    def blank_spell(cls, value: object) -> object:
        if value == "":
            return None
        return value

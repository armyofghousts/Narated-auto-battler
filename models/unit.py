from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class UnitDef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    faction: str = Field(min_length=1)
    types: list[str] = Field(min_length=1)
    cost: int = Field(ge=0)
    attack: int = Field(ge=0)
    defense: int = Field(ge=0)
    health: int = Field(gt=0)
    line: int = Field(ge=1, le=3)
    image: str | None = None

    @property
    def is_mage(self) -> bool:
        return "mage" in self.types

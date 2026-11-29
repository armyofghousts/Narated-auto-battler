from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SpellDef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    faction: str = Field(min_length=1)
    description: str
    effect: dict[str, Any]

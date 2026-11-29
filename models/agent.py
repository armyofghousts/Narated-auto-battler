from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from models.army import ArmyUnit


class ArmyBuildOutput(BaseModel):
    """Structured army returned by the army-builder and optimizer agents."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    faction: str
    units: list[ArmyUnit]
    spell_id: str | None = Field(default=None, alias="spellId")
    total_points: int = Field(alias="totalPoints")
    strategy: str = Field(min_length=1)

    @field_validator("spell_id", mode="before")
    @classmethod
    def blank_spell(cls, value: object) -> object:
        if value == "":
            return None
        return value


class OptimizerOutput(ArmyBuildOutput):
    """The model explains the changes. Python still ranks the simulations."""


class TraceStep(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    step: int
    tool_calls: list[dict[str, Any]] = Field(default_factory=list, alias="toolCalls")
    validation_errors: list[str] = Field(default_factory=list, alias="validationErrors")
    assistant_message: str | None = Field(default=None, alias="assistantMessage")


class NarrationBeat(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    round_number: int = Field(alias="round")
    text: str


class Narration(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    events: list[NarrationBeat]
    summary: str
    tactical_assessment: str = Field(alias="tacticalAssessment")
    source: str = "ai"


class AgentTrace(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    task: str
    model: str
    input: dict[str, Any]
    steps: list[TraceStep] = Field(default_factory=list)
    final_output: dict[str, Any] | None = Field(default=None, alias="finalOutput")
    termination_reason: str = Field(alias="terminationReason")
    simulation_count: int = Field(default=0, alias="simulationCount")
    validation_errors: list[str] = Field(default_factory=list, alias="validationErrors")

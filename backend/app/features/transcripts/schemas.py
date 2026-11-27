from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class ManualSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=100)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=8000)


class ManualTranscript(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision_id: UUID | None
    segments: list[ManualSegment] = Field(max_length=10000)

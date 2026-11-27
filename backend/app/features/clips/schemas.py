from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TimeRange(Strict):
    start_ms: int = Field(ge=0, strict=True)
    end_ms: int = Field(gt=0, strict=True)

    @model_validator(mode="after")
    def valid(self):
        if not 0 < self.end_ms - self.start_ms <= 60000:
            raise ValueError("Clip duration must be 1..60000ms")
        return self


class CropCenter(Strict):
    x: float = Field(ge=0, le=1, default=0.5)
    y: float = Field(ge=0, le=1, default=0.5)


class Cue(Strict):
    id: str = Field(min_length=1, max_length=100)
    start_ms: int = Field(ge=0, strict=True)
    end_ms: int = Field(gt=0, strict=True)
    text: str = Field(min_length=1, max_length=2000)


class ClipDocument(Strict):
    source_id: UUID
    transcript_revision_id: UUID | None = None
    segment_ids: list[str] = Field(default_factory=list, max_length=500)
    product_id: UUID | None = None
    range: TimeRange
    ratio: Literal["original", "1:1", "3:4", "9:16"] = "original"
    crop_center: CropCenter = Field(default_factory=CropCenter)
    title: str = Field(min_length=1, max_length=200)
    cover_ms: int = Field(ge=0, strict=True)
    cues: list[Cue] = Field(default_factory=list, max_length=500)
    copy_text: str = Field(default="", max_length=8000, alias="copy")
    cover_text: str = Field(default="", max_length=80)
    burn_subtitles: bool = True


class CreateClip(Strict):
    document: ClipDocument


class SaveClip(CreateClip):
    expected_revision_id: UUID


class ExpectedRevision(Strict):
    expected_revision_id: UUID


class Draft(Strict):
    transcript_revision_id: UUID
    segment_ids: list[str] = Field(min_length=1, max_length=500)
    title: str | None = Field(default=None, max_length=200)

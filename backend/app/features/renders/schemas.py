from pydantic import BaseModel, ConfigDict, Field


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start_ms: int = Field(default=0, ge=0, strict=True)

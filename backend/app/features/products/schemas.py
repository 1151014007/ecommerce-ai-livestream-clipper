from pydantic import BaseModel, ConfigDict, Field
from uuid import UUID


class NewProduct(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    sku: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=100)
    keywords: list[str] = Field(default_factory=list, max_length=10)
    confirmed: bool = False
    archived: bool = False
    segment_ids: list[str] = Field(default_factory=list, max_length=1000)
    expected_transcript_revision_id: UUID | None = None


class EditProduct(NewProduct):
    expected_version: int = Field(ge=0)

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    segment_id: str = Field(min_length=1, max_length=100)
    quote: str = Field(min_length=2, max_length=200)


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    segment_ids: list[str] = Field(min_length=1, max_length=30)
    title: str = Field(min_length=2, max_length=60)
    reason: str = Field(min_length=1, max_length=180)
    category: Literal["product_intro", "selling_point", "demonstration", "faq", "offer", "unboxing", "cta"]
    product_id: str | None = None
    evidence_quotes: list[Evidence] = Field(default_factory=list, max_length=30)


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidates: list[dict] = Field(max_length=10)

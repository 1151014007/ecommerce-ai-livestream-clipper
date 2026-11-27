from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ApproveClip(Strict):
    review_digest: str = Field(pattern="^[a-f0-9]{64}$")
    expected_revision_id: UUID
    artifact_id: UUID
    reviewed_content: bool
    reviewed_rights: bool
    acknowledge_client_source: bool = False
    acknowledge_approximate: bool = False


class PackageRequest(Strict):
    approval_ids: list[UUID] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def distinct(self):
        if len(set(self.approval_ids)) != len(self.approval_ids):
            raise ValueError("Duplicate approvals")
        return self

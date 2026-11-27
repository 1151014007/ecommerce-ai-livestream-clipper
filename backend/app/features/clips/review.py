from typing import Annotated, Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from app.contracts import Actor
from app.dependencies.auth import get_actor
from app.features.clips.models import ClipOutput
from app.features.clips.service import ClipService
from app.features.clips.schemas import ExpectedRevision
from app.features.clips.copy import CopyService

router = APIRouter(prefix="/api/v1/clips", tags=["clip-content"])
Owner = Annotated[Actor, Depends(get_actor)]


class AdoptCopy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision_id: UUID
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=2000)
    acknowledged: bool


@router.post("/{clip_id}/copy/quote")
async def plan_copy(clip_id: UUID, body: ExpectedRevision, request: Request, actor: Owner):
    return await CopyService(request.app.state.db, request.app.state.settings).plan(
        actor, clip_id, body.expected_revision_id
    )


@router.post("/{clip_id}/copy/{output_id}/adopt")
async def adopt_copy(clip_id: UUID, output_id: UUID, body: AdoptCopy, request: Request, actor: Owner):
    return await CopyService(request.app.state.db, request.app.state.settings).adopt(
        actor, clip_id, output_id, body
    )


@router.get("/{clip_id}/outputs")
async def outputs(
    clip_id: UUID, request: Request, actor: Owner, kind: Literal["copy", "cover"] | None = None
):
    db = request.app.state.db
    cfg = request.app.state.settings
    async with db.session() as session:
        clip = await ClipService(db, cfg).owned_clip(session, actor, clip_id)
        stmt = select(ClipOutput).where(ClipOutput.clip_id == clip.id, ClipOutput.owner_id == actor.user_id)
        if kind:
            stmt = stmt.where(ClipOutput.kind == kind)
        rows = await session.scalars(stmt.order_by(ClipOutput.created_at.desc(), ClipOutput.id).limit(100))
        return {
            "items": [
                {
                    "id": str(row.id),
                    "kind": row.kind,
                    "base_revision_id": str(row.base_revision_id),
                    "current": row.base_revision_id == clip.revision_id,
                    "value": row.value,
                }
                for row in rows
            ]
        }

from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, Query, Request
from app.contracts import Actor
from app.dependencies.auth import get_actor
from app.features.clips.schemas import CreateClip, SaveClip, ExpectedRevision, Draft
from app.features.clips.service import ClipService

router = APIRouter(prefix="/api/v1", tags=["clips"])
Owner = Annotated[Actor, Depends(get_actor)]


def service(request):
    return ClipService(request.app.state.db, request.app.state.settings)


@router.get("/clips")
async def listing(
    request: Request,
    actor: Owner,
    source_id: UUID | None = None,
    q: str = Query("", max_length=100),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
):
    return await service(request).list(actor, source_id, q, offset, limit)


@router.post("/sources/{source_id}/clips/draft")
async def draft(source_id: UUID, body: Draft, request: Request, actor: Owner):
    return await service(request).draft(actor, source_id, body)


@router.post("/sources/{source_id}/clips")
async def create(source_id: UUID, body: CreateClip, request: Request, actor: Owner):
    return await service(request).save(actor, source_id, body.document)


@router.get("/clips/{clip_id}")
async def get(clip_id: UUID, request: Request, actor: Owner):
    return await service(request).get(actor, clip_id)


@router.put("/clips/{clip_id}")
async def save(clip_id: UUID, body: SaveClip, request: Request, actor: Owner):
    current = await service(request).get(actor, clip_id)
    return await service(request).save(
        actor, UUID(current["source_id"]), body.document, clip_id, body.expected_revision_id
    )


@router.get("/clips/{clip_id}/revisions")
async def history(clip_id: UUID, request: Request, actor: Owner):
    return await service(request).history(actor, clip_id)


@router.get("/clips/{clip_id}/revisions/{revision_id}")
async def revision(clip_id: UUID, revision_id: UUID, request: Request, actor: Owner):
    return await service(request).get(actor, clip_id, revision_id)


@router.post("/clips/{clip_id}/revisions/{revision_id}/adopt")
async def adopt(clip_id: UUID, revision_id: UUID, body: ExpectedRevision, request: Request, actor: Owner):
    return await service(request).adopt(actor, clip_id, revision_id, body.expected_revision_id)

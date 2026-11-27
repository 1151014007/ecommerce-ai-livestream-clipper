from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from app.contracts import Actor
from app.dependencies.auth import get_actor
from app.features.clips.schemas import ExpectedRevision
from app.features.renders.schemas import PreviewRequest
from app.features.renders.service import RenderService

router = APIRouter(prefix="/api/v1", tags=["renders"])
Owner = Annotated[Actor, Depends(get_actor)]


def service(request):
    return RenderService(request.app.state.db, request.app.state.settings)


@router.post("/clips/{clip_id}/render/quote")
async def plan(clip_id: UUID, body: ExpectedRevision, request: Request, actor: Owner):
    return await service(request).plan(actor, clip_id, body.expected_revision_id)


@router.post("/sources/{source_id}/preview/quote")
async def preview_plan(source_id: UUID, body: PreviewRequest, request: Request, actor: Owner):
    return await service(request).plan_preview(actor, source_id, body.start_ms)


@router.get("/sources/{source_id}/preview")
async def preview(source_id: UUID, request: Request, actor: Owner, start_ms: int = Query(0, ge=0)):
    return await service(request).preview(actor, source_id, start_ms)


@router.get("/artifacts/{artifact_id}")
async def get(artifact_id: UUID, request: Request, actor: Owner):
    return await service(request).get(actor, artifact_id)


@router.get("/artifacts/{artifact_id}/files/{filename}")
async def file(artifact_id: UUID, filename: str, request: Request, actor: Owner):
    path, mime = await service(request).file(actor, artifact_id, filename)
    return FileResponse(path, media_type=mime, filename=filename, content_disposition_type="inline")

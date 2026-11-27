from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse

from app.contracts import Actor
from app.dependencies.auth import get_actor
from app.features.sources.schemas import CompleteUpload, NewSource, NewUpload, UpdateRights
from app.features.sources.service import SourceService

router = APIRouter(prefix="/api/v1", tags=["sources"])
Owner = Annotated[Actor, Depends(get_actor)]


def service(request: Request):
    return SourceService(request.app.state.db, request.app.state.settings)


@router.get("/sources")
async def sources(
    request: Request,
    actor: Owner,
    q: str = Query("", max_length=200),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
):
    return await service(request).list(actor, q, offset, limit)


@router.post("/sources", status_code=201)
async def create(body: NewSource, request: Request, actor: Owner):
    return await service(request).create(actor, body)


@router.get("/sources/{source_id}")
async def source(source_id: UUID, request: Request, actor: Owner):
    return await service(request).get(actor, source_id)


@router.patch("/sources/{source_id}/rights")
async def rights(source_id: UUID, body: UpdateRights, request: Request, actor: Owner):
    return await service(request).update_rights(actor, source_id, body)


@router.post("/sources/{source_id}/uploads", status_code=201)
async def init_upload(source_id: UUID, body: NewUpload, request: Request, actor: Owner):
    return await service(request).init_upload(actor, source_id, body)


@router.get("/uploads/{upload_id}")
async def upload(upload_id: UUID, request: Request, actor: Owner):
    return await service(request).upload_status(actor, upload_id)


@router.put("/uploads/{upload_id}/parts/{index}")
async def part(upload_id: UUID, index: int, request: Request, actor: Owner):
    return await service(request).part(actor, upload_id, index, request)


@router.post("/uploads/{upload_id}/complete")
async def complete(upload_id: UUID, body: CompleteUpload, request: Request, actor: Owner):
    return await service(request).complete(actor, upload_id, body)


@router.get("/sources/{source_id}/media")
async def media(source_id: UUID, request: Request, actor: Owner):
    path, mime, filename = await service(request).media(actor, source_id)
    return FileResponse(path, media_type=mime, filename=filename, content_disposition_type="inline")

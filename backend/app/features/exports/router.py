from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from app.contracts import Actor
from app.dependencies.auth import get_actor
from app.features.exports.approval import ApprovalService
from app.features.exports.schemas import ApproveClip, PackageRequest
from app.features.exports.service import ExportService

router = APIRouter(prefix="/api/v1", tags=["exports"])
Owner = Annotated[Actor, Depends(get_actor)]


def approvals(request):
    return ApprovalService(request.app.state.db, request.app.state.settings)


def exports(request):
    return ExportService(request.app.state.db, request.app.state.settings)


@router.get("/clips/{clip_id}/export-review")
async def inspect(clip_id: UUID, request: Request, actor: Owner):
    return await approvals(request).inspect(actor, clip_id)


@router.post("/clips/{clip_id}/approve")
async def approve(clip_id: UUID, body: ApproveClip, request: Request, actor: Owner):
    return await approvals(request).approve(actor, clip_id, body)


@router.get("/approvals")
async def listing_approvals(request: Request, actor: Owner, source_id: UUID | None = None):
    return await approvals(request).list(actor, source_id)


@router.post("/exports/quote")
async def plan(body: PackageRequest, request: Request, actor: Owner):
    return await exports(request).plan(actor, body.approval_ids)


@router.get("/exports")
async def listing(
    request: Request, actor: Owner, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
    q: str = Query("", max_length=100),
):
    return await exports(request).list(actor, offset, limit, q)


@router.get("/exports/{export_id}")
async def get(export_id: UUID, request: Request, actor: Owner):
    return await exports(request).get(actor, export_id)


@router.get("/exports/{export_id}/file")
async def file(export_id: UUID, request: Request, actor: Owner):
    path = await exports(request).file(actor, export_id)
    return FileResponse(path, media_type="application/zip", filename=f"clip-studio-{str(export_id)[:8]}.zip")

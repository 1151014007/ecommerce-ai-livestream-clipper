from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, Query, Request
from app.contracts import Actor
from app.dependencies.auth import get_actor
from app.features.transcripts.schemas import ManualTranscript
from app.features.transcripts.service import TranscriptService

router = APIRouter(prefix="/api/v1/sources/{source_id}/transcript", tags=["transcripts"])
Owner = Annotated[Actor, Depends(get_actor)]


def service(request):
    return TranscriptService(request.app.state.db, request.app.state.settings)


@router.post("/quote")
async def quote(source_id: UUID, request: Request, actor: Owner):
    return await service(request).plan(actor, source_id)


@router.get("")
async def get(source_id: UUID, request: Request, actor: Owner):
    return await service(request).get(actor, source_id)


@router.put("")
async def manual(source_id: UUID, body: ManualTranscript, request: Request, actor: Owner):
    return await service(request).manual(actor, source_id, body)


@router.get("/revisions/{revision_id}")
async def revision(source_id: UUID, revision_id: UUID, request: Request, actor: Owner):
    return await service(request).get(actor, source_id, revision_id)


@router.get("/search")
async def search(
    source_id: UUID, request: Request, actor: Owner, q: str = Query(min_length=1, max_length=100)
):
    return await service(request).search(actor, source_id, q)

import asyncio
import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict

from app.contracts import Actor, DomainError
from app.dependencies.auth import get_actor
from app.jobs.service import JobService, TERMINAL

router = APIRouter(prefix="/api/v1", tags=["jobs"])
Owner = Annotated[Actor, Depends(get_actor)]


def service(request):
    return JobService(request.app.state.db, request.app.state.settings)


class Submit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote_id: UUID


@router.post("/jobs", status_code=201)
async def submit(body: Submit, request: Request, actor: Owner, idempotency_key: str = Header("")):
    return await service(request).submit(actor, body.quote_id, idempotency_key)


@router.get("/jobs")
async def jobs(request: Request, actor: Owner, source_id: UUID | None = None):
    return await service(request).list(actor, source_id)


@router.get("/jobs/{job_id}")
async def job(job_id: UUID, request: Request, actor: Owner):
    return await service(request).get(actor, job_id)


@router.post("/jobs/{job_id}/cancel")
async def cancel(job_id: UUID, request: Request, actor: Owner):
    return await service(request).cancel(actor, job_id)


@router.get("/usage")
async def usage(request: Request, actor: Owner):
    return await service(request).usage(actor)


@router.post("/jobs/{job_id}/resume")
async def resume(job_id: UUID, request: Request, actor: Owner):
    return await service(request).resume_checkpoints(actor, job_id)


@router.get("/jobs/{job_id}/events")
async def events(
    job_id: UUID,
    request: Request,
    actor: Owner,
    after: int = Query(0, ge=0),
    last_event_id: str = Header("0"),
):
    svc = service(request)
    await svc.get(actor, job_id)
    try:
        cursor = max(after, int(last_event_id))
    except ValueError:
        raise DomainError(422, "invalid_cursor", "事件位置不正确") from None

    async def stream():
        nonlocal cursor
        while not await request.is_disconnected():
            batch = await svc.events(actor, job_id, cursor)
            for item in batch:
                cursor = item["seq"]
                yield f"id: {cursor}\nevent: job\ndata: {json.dumps(item, ensure_ascii=False)}\n\n"
            current = await svc.get(actor, job_id)
            if current["state"] in TERMINAL and cursor >= current["event_seq"]:
                break
            yield ": keepalive\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )

from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, Request
from app.contracts import Actor
from app.dependencies.auth import get_actor
from app.features.analysis.service import AnalysisService
from app.features.analysis.review import ReviewService, ReviewDecision

router = APIRouter(prefix="/api/v1", tags=["analysis"])
Owner = Annotated[Actor, Depends(get_actor)]


def service(request):
    return AnalysisService(request.app.state.db, request.app.state.settings)


@router.post("/sources/{source_id}/analysis/quote")
async def quote(source_id: UUID, request: Request, actor: Owner):
    return await service(request).plan(actor, source_id)


@router.get("/sources/{source_id}/analysis")
async def runs(source_id: UUID, request: Request, actor: Owner):
    return await service(request).list(actor, source_id)


@router.get("/analysis-runs/{run_id}")
async def run(run_id: UUID, request: Request, actor: Owner):
    return await service(request).get(actor, run_id)


@router.get("/analysis-runs/{run_id}/proposals")
async def proposals(run_id: UUID, request: Request, actor: Owner):
    return await ReviewService(request.app.state.db, request.app.state.settings).proposals(actor, run_id)


@router.post("/analysis-runs/{run_id}/review")
async def review(run_id: UUID, body: ReviewDecision, request: Request, actor: Owner):
    return await ReviewService(request.app.state.db, request.app.state.settings).decide(actor, run_id, body)

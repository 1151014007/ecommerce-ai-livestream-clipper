from typing import Annotated
from fastapi import APIRouter, Depends, Request
from app.contracts import Actor
from app.dependencies.auth import get_actor

router = APIRouter(prefix="/api/v1", tags=["workspace"])


@router.get("/settings")
async def settings(request: Request, actor: Annotated[Actor, Depends(get_actor)]):
    cfg = request.app.state.settings
    return {
        "cloud_enabled": cfg.cloud_enabled,
        "cloud_bulk_enabled": cfg.cloud_bulk_enabled,
        "text_model": cfg.answer_model,
        "asr_model": cfg.asr_model,
        "daily_reserved_limit": str(cfg.cloud_daily_limit_credits),
        "registration_enabled": False,
        "local_video_max_gib": 8,
        "uploaded_video_max_gib": 1,
        "clip_max_seconds": 60,
        "package_max_mib": 250,
    }

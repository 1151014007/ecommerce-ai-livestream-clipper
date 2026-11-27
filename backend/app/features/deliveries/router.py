from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, Request
from app.contracts import Actor
from app.dependencies.auth import get_actor
from app.features.deliveries.adapter import DisabledMaterialCenter
from app.features.deliveries.schemas import DeliveryRequest
from app.features.deliveries.service import DeliveryService

router = APIRouter(prefix="/api/v1", tags=["deliveries"])
Owner = Annotated[Actor, Depends(get_actor)]


@router.get("/delivery-targets")
async def targets(actor: Owner):
    return {"items": [DisabledMaterialCenter().describe()]}


@router.post("/exports/{export_id}/deliveries")
async def send(export_id: UUID, body: DeliveryRequest, request: Request, actor: Owner):
    return await DeliveryService(request.app.state.db, request.app.state.settings).send(
        actor, export_id, body
    )

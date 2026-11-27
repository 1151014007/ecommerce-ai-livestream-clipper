from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict


class DeliveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: Literal["material_center"]
    request_id: UUID

from typing import Protocol
from app.contracts import DomainError


class IntakeAdapter(Protocol):
    async def deliver(self, descriptor: dict, request_id: str) -> dict: ...


class DisabledMaterialCenter:
    def describe(self):
        return {
            "id": "material_center",
            "name": "素材中心",
            "enabled": False,
            "reason": "当前素材中心尚未提供可用的内容包接收与索引接口",
        }

    async def deliver(self, descriptor, request_id):
        raise DomainError(
            409, "delivery_not_configured", "素材中心接收接口尚未配置；内容包可下载，不会伪造交付成功"
        )

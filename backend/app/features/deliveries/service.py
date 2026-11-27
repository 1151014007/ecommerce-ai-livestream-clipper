from uuid import UUID
from app.features.deliveries.adapter import DisabledMaterialCenter
from app.features.exports.approval import ApprovalService
from app.features.exports.service import ExportService


class DeliveryService(ExportService):
    async def send(self, actor, export_id, body):
        async with self.db.session() as session:
            export = await self.owned_export(session, actor, export_id)
            for item in export.manifest["completed"]:
                await ApprovalService(self.db, self.cfg).validate(session, actor, UUID(item["approval_id"]))
            descriptor = {
                "schema": "live-clip-package/v1",
                "export_id": str(export.id),
                "sha256": export.sha256,
                "size_bytes": export.size_bytes,
                "manifest": export.manifest,
            }
        return await DisabledMaterialCenter().deliver(descriptor, str(body.request_id))

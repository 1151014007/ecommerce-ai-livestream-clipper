from app.features.renders.service import RenderService


class RenderHandler:
    def __init__(self, db, cfg):
        self.service = RenderService(db, cfg)

    async def __call__(self, context, command):
        if command["payload"].get("operation") == "verify_client":
            from app.features.renders.client_verify import ClientVerificationService

            return await ClientVerificationService(self.service.db, self.service.cfg).render(context, command)
        return await self.service.render(context, command)

from app.features.renders.service import RenderService


class RenderHandler:
    def __init__(self, db, cfg):
        self.service = RenderService(db, cfg)

    async def __call__(self, context, command):
        return await self.service.render(context, command)

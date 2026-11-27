from app.features.exports.service import ExportService


class PackageHandler:
    def __init__(self, db, cfg):
        self.service = ExportService(db, cfg)

    async def __call__(self, context, command):
        return await self.service.build(context, command)

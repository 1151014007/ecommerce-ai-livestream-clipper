from app.jobs.handlers.asr import ASRHandler
from app.jobs.handlers.analysis import AnalysisHandler
from app.jobs.handlers.render import RenderHandler
from app.jobs.handlers.clip_copy import CopyHandler
from app.features.clips.cover import CoverHandler
from app.jobs.handlers.package import PackageHandler


def load_handlers(db, cfg):
    return {
        "transcribe": ASRHandler(db, cfg),
        "analyze": AnalysisHandler(db, cfg),
        "render": RenderHandler(db, cfg),
        "copy": CopyHandler(db, cfg),
        "cover": CoverHandler(db, cfg),
        "package": PackageHandler(db, cfg),
    }

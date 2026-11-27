from app.jobs.handlers.asr import ASRHandler
from app.jobs.handlers.analysis import AnalysisHandler
from app.jobs.handlers.render import RenderHandler


def load_handlers(db, cfg):
    return {"transcribe": ASRHandler(db, cfg), "analyze": AnalysisHandler(db, cfg), "render": RenderHandler(db,cfg)}

from app.jobs.handlers.asr import ASRHandler


def load_handlers(db, cfg):
    return {"transcribe": ASRHandler(db, cfg)}

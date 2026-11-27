from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.contracts import DomainError
from app.core.config import get_settings
from app.core.db import Database
from app.features.identity.router import router as identity_router
from app.features.sources.router import router as sources_router
from app.jobs.router import router as jobs_router
from app.features.sources.audio import router as audio_router
from app.features.transcripts.router import router as transcripts_router
from app.features.products.router import router as products_router
from app.features.analysis.router import router as analysis_router
from app.features.clips.router import router as clips_router
from app.features.renders.router import router as renders_router
from app.features.renders.receipts import router as receipts_router
from app.features.clips.review import router as clip_content_router
from app.features.clips.cover import router as clip_cover_router
from app.features.exports.router import router as exports_router
from app.features.renders.client_verify import router as client_verify_router
from app.features.deliveries.router import router as deliveries_router
from app.features.workspace import router as workspace_router


def create_app(cfg=None, db=None):
    cfg = cfg or get_settings()
    cfg.validate_runtime()
    database = db or Database(cfg.database_url)

    @asynccontextmanager
    async def lifespan(app):
        yield
        if db is None:
            await database.close()

    app = FastAPI(title='Clip Studio · 电商直播切片', version='0.1.0', lifespan=lifespan)
    app.state.settings, app.state.db = cfg, database
    app.add_middleware(CORSMiddleware, allow_origins=cfg.cors_origins.split(','), allow_credentials=True,
                       allow_methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH'], allow_headers=['Content-Type', 'X-CSRF-Token', 'Idempotency-Key'])

    @app.exception_handler(DomainError)
    async def domain_error(request, error):
        return JSONResponse({'code': error.code, 'message': error.message}, status_code=error.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        return JSONResponse({'code': 'invalid_input', 'message': '输入格式或范围不正确',
                             'fields': [str(e['loc'][-1]) for e in error.errors()]}, status_code=422)

    @app.middleware('http')
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Cross-Origin-Opener-Policy'] = 'same-origin'
        response.headers['Cross-Origin-Embedder-Policy'] = 'require-corp'
        response.headers['Cross-Origin-Resource-Policy'] = 'same-origin'
        if request.url.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'private, no-store'
        return response

    @app.get('/health/live')
    async def live():
        return {'status': 'ok'}

    @app.get('/health/ready')
    async def ready():
        ok = await database.ready()
        return JSONResponse({'status': 'ready' if ok else 'unavailable'}, status_code=200 if ok else 503)

    app.include_router(identity_router)
    app.include_router(sources_router)
    app.include_router(jobs_router)
    app.include_router(audio_router)
    app.include_router(transcripts_router)
    app.include_router(products_router)
    app.include_router(analysis_router)
    app.include_router(clips_router)
    app.include_router(renders_router)
    app.include_router(receipts_router)
    app.include_router(clip_content_router)
    app.include_router(clip_cover_router)
    app.include_router(exports_router)
    app.include_router(client_verify_router)
    app.include_router(deliveries_router)
    app.include_router(workspace_router)
    return app


app = create_app()

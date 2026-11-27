from datetime import datetime, timezone
import hmac

from fastapi import Request

from app.contracts import Actor, DomainError
from app.core.security import digest_token
from app.features.identity.models import Session


async def get_actor(request: Request) -> Actor:
    token = request.cookies.get("clipper_session", "")
    if not token:
        raise DomainError(401, "unauthenticated", "请先登录")
    cfg = request.app.state.settings
    secret = cfg.session_secret.get_secret_value()
    async with request.app.state.db.session() as db:
        session = await db.get(Session, digest_token(secret, token))
        if session is None or session.expires_at <= datetime.now(timezone.utc):
            raise DomainError(401, "unauthenticated", "登录已过期，请重新登录")
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            csrf = request.headers.get("X-CSRF-Token", "")
            cookie_csrf = request.cookies.get("clipper_csrf", "")
            if not csrf or not hmac.compare_digest(csrf, cookie_csrf) or not hmac.compare_digest(
                digest_token(secret, csrf), session.csrf_digest):
                raise DomainError(403, "csrf_invalid", "请求已失效，请刷新后重试")
        return Actor(session.user_id)

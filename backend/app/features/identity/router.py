from datetime import datetime, timedelta, timezone
import secrets

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from starlette.concurrency import run_in_threadpool

from app.contracts import Actor, DomainError
from app.core.security import digest_token, verify_password
from app.dependencies.auth import get_actor
from app.features.identity.models import Session, User

router = APIRouter(prefix="/api/v1/auth", tags=["identity"])


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=1024, repr=False)


@router.post("/login")
async def login(data: LoginInput, request: Request, response: Response):
    async with request.app.state.db.session() as db:
        user = await db.scalar(select(User).where(User.username == data.username))
        valid = await run_in_threadpool(verify_password, user.password_hash if user else None, data.password)
        if not valid:
            raise DomainError(401, "invalid_credentials", "用户名或密码不正确")
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        cfg = request.app.state.settings
        secret = cfg.session_secret.get_secret_value()
        db.add(Session(digest=digest_token(secret, token), user_id=user.id,
                       csrf_digest=digest_token(secret, csrf),
                       expires_at=datetime.now(timezone.utc) + timedelta(hours=8)))
        await db.execute(delete(Session).where(Session.expires_at < datetime.now(timezone.utc)))
        response.set_cookie("clipper_session", token, httponly=True, secure=cfg.cookie_secure,
                            samesite="lax", max_age=8 * 3600)
        response.set_cookie("clipper_csrf", csrf, secure=cfg.cookie_secure, samesite="lax", max_age=8 * 3600)
        return {"id": str(user.id), "username": user.username}


@router.get("/me")
async def me(request: Request, actor: Actor = Depends(get_actor)):
    async with request.app.state.db.session() as db:
        user = await db.get(User, actor.user_id)
        if user is None:
            raise DomainError(401, "unauthenticated", "请重新登录")
        return {"id": str(user.id), "username": user.username}


@router.post("/logout", status_code=204)
async def logout(request: Request, actor: Actor = Depends(get_actor)):
    secret = request.app.state.settings.session_secret.get_secret_value()
    token = request.cookies.get("clipper_session", "")
    async with request.app.state.db.session() as db:
        await db.execute(delete(Session).where(Session.digest == digest_token(secret, token)))
    response = Response(status_code=204)
    response.delete_cookie("clipper_session")
    response.delete_cookie("clipper_csrf")
    return response


@router.post("/register")
async def register():
    raise DomainError(403, "registration_closed", "当前不开放注册，请由本地初始化工具创建账号")

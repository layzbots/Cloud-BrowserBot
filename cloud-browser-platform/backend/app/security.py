import datetime as dt
import hashlib
import os
import secrets
from pathlib import Path
from typing import Optional
import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.models import User, utcnow

settings = get_settings()


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_secure_token(nbytes: int = 32) -> tuple[str, str]:
    raw = secrets.token_urlsafe(nbytes)
    return raw, hash_token(raw)


def create_jwt_for_user(discord_id: str, username: str, is_admin: bool) -> str:
    now = utcnow()
    payload = {
        "sub": discord_id,
        "username": username,
        "is_admin": is_admin,
        "iat": int(now.timestamp()),
        "exp": int((now + dt.timedelta(hours=settings.JWT_EXPIRE_HOURS)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_jwt(token: str) -> dict:
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session token",
        ) from exc


def safe_join(base_dir: Path, *parts: str) -> Path:
    """Prevent path traversal outside base_dir."""
    base_resolved = base_dir.resolve()
    target = (base_resolved.joinpath(*parts)).resolve()
    if target != base_resolved and base_resolved not in target.parents:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid path: traversal detected",
        )
    return target


def validate_discord_id(discord_id: str) -> str:
    if not discord_id or not discord_id.isdigit() or len(discord_id) > 32:
        raise HTTPException(status_code=400, detail="Invalid Discord user ID")
    return discord_id


async def get_or_create_user(
    db: AsyncSession, discord_id: str, username: Optional[str] = None, avatar: Optional[str] = None
) -> User:
    validate_discord_id(discord_id)
    res = await db.execute(select(User).where(User.discord_id == discord_id))
    user = res.scalar_one_or_none()
    is_admin = discord_id in settings.admin_id_list
    if user is None:
        user = User(
            discord_id=discord_id,
            username=username or f"User-{discord_id[-4:]}",
            avatar=avatar,
            is_admin=is_admin,
            max_ram_mb=settings.DEFAULT_RAM_MB,
            max_cpu_cores=settings.DEFAULT_CPU_CORES,
            max_tabs=settings.DEFAULT_MAX_TABS,
            max_storage_mb=settings.DEFAULT_STORAGE_MB,
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
    else:
        changed = False
        if username and user.username != username:
            user.username = username
            changed = True
        if avatar is not None and user.avatar != avatar:
            user.avatar = avatar
            changed = True
        if is_admin and not user.is_admin:
            user.is_admin = True
            changed = True
        user.last_seen_at = utcnow()
        if changed:
            await db.commit()
            await db.refresh(user)
    return user


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
    authorization: Optional[str] = Header(default=None),
    x_bot_api_key: Optional[str] = Header(default=None),
    x_discord_user_id: Optional[str] = Header(default=None),
    x_discord_username: Optional[str] = Header(default=None),
) -> User:
    # 1. Authenticated Discord Bot request
    if x_bot_api_key:
        if not secrets.compare_digest(x_bot_api_key, settings.INTERNAL_API_KEY):
            raise HTTPException(status_code=401, detail="Invalid bot API key")
        if not x_discord_user_id:
            raise HTTPException(status_code=400, detail="Missing X-Discord-User-Id header")
        return await get_or_create_user(db, x_discord_user_id, username=x_discord_username)

    # 2. Bearer JWT from Dashboard
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    elif "cb_session" in request.cookies:
        token = request.cookies.get("cb_session")

    if not token:
        raise HTTPException(status_code=401, detail="Authentication required")

    payload = decode_jwt(token)
    discord_id = payload.get("sub")
    if not discord_id:
        raise HTTPException(status_code=401, detail="Invalid token subject")

    return await get_or_create_user(db, discord_id, username=payload.get("username"))


async def require_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin and user.discord_id not in settings.admin_id_list:
        raise HTTPException(status_code=403, detail="Administrator privileges required")
    return user

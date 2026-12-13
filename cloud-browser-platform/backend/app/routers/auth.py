import secrets
from urllib.parse import urlencode
import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.models import User
from app.schemas import UserOut
from app.security import create_jwt_for_user, get_current_user, get_or_create_user

router = APIRouter(prefix="/auth", tags=["auth"])
settings = get_settings()

# In-memory OAuth2 state store (short-lived)
_oauth_states: set[str] = set()


@router.get("/discord/login")
async def discord_login():
    if not settings.DISCORD_CLIENT_ID:
        raise HTTPException(status_code=500, detail="DISCORD_CLIENT_ID is not configured")
    state = secrets.token_urlsafe(24)
    _oauth_states.add(state)
    params = urlencode(
        {
            "client_id": settings.DISCORD_CLIENT_ID,
            "redirect_uri": settings.DISCORD_REDIRECT_URI,
            "response_type": "code",
            "scope": "identify",
            "state": state,
        }
    )
    return {"url": f"https://discord.com/api/oauth2/authorize?{params}"}


@router.get("/discord/callback")
async def discord_callback(code: str, state: str, db: AsyncSession = Depends(get_db)):
    if state not in _oauth_states:
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth2 state")
    _oauth_states.discard(state)

    async with httpx.AsyncClient(timeout=15.0) as client:
        token_resp = await client.post(
            "https://discord.com/api/oauth2/token",
            data={
                "client_id": settings.DISCORD_CLIENT_ID,
                "client_secret": settings.DISCORD_CLIENT_SECRET,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings.DISCORD_REDIRECT_URI,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if token_resp.status_code != 200:
            raise HTTPException(status_code=400, detail="Failed to exchange Discord OAuth2 code")
        access_token = token_resp.json().get("access_token")

        user_resp = await client.get(
            "https://discord.com/api/users/@me",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if user_resp.status_code != 200:
            raise HTTPException(status_code=400, detail="Failed to fetch Discord user profile")
        u = user_resp.json()

    discord_id = str(u["id"])
    username = u.get("global_name") or u.get("username") or "DiscordUser"
    avatar_hash = u.get("avatar")
    avatar_url = (
        f"https://cdn.discordapp.com/avatars/{discord_id}/{avatar_hash}.png" if avatar_hash else None
    )

    user = await get_or_create_user(db, discord_id, username=username, avatar=avatar_url)
    jwt_token = create_jwt_for_user(user.discord_id, user.username, user.is_admin)

    redirect = RedirectResponse(url=f"{settings.FRONTEND_URL}/auth/callback?token={jwt_token}")
    redirect.set_cookie(
        key="cb_session",
        value=jwt_token,
        httponly=True,
        samesite="lax",
        secure=settings.FRONTEND_URL.startswith("https://"),
        max_age=settings.JWT_EXPIRE_HOURS * 3600,
    )
    return redirect


@router.get("/me", response_model=UserOut)
async def get_me(user: User = Depends(get_current_user)):
    return UserOut(
        discord_id=user.discord_id,
        username=user.username,
        avatar=user.avatar,
        is_admin=user.is_admin,
        max_ram_mb=user.max_ram_mb,
        max_cpu_cores=user.max_cpu_cores,
        max_tabs=user.max_tabs,
        max_storage_mb=user.max_storage_mb,
        auto_backup_enabled=user.auto_backup_enabled,
        last_tab_policy=user.last_tab_policy,
    )


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie("cb_session")
    return {"ok": True}

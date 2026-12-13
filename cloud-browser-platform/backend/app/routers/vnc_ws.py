import asyncio
from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import websockets

from app.config import get_settings
from app.database import AsyncSessionLocal, get_db
from app.models import AccessToken, BrowserInstance, BrowserState, LogLevel, utcnow
from app.security import hash_token
from app.services.logging_service import record_log

router = APIRouter(tags=["remote-session"])
settings = get_settings()


async def _validate_session_token(db: AsyncSession, raw_token: str) -> tuple[AccessToken, BrowserInstance]:
    tok_hash = hash_token(raw_token)
    res = await db.execute(select(AccessToken).where(AccessToken.token_hash == tok_hash))
    tok = res.scalar_one_or_none()
    if not tok or tok.revoked:
        raise HTTPException(status_code=403, detail="Invalid or revoked session token")

    exp = tok.expires_at
    if exp.tzinfo is None:
        import datetime as dt
        exp = exp.replace(tzinfo=dt.timezone.utc)
    if exp < utcnow():
        raise HTTPException(status_code=403, detail="Session token expired")

    b_res = await db.execute(select(BrowserInstance).where(BrowserInstance.id == tok.browser_id))
    browser = b_res.scalar_one_or_none()
    if not browser or browser.state != BrowserState.ONLINE or not browser.ws_port:
        raise HTTPException(status_code=409, detail="Target browser is not ONLINE")

    return tok, browser


@router.get("/api/sessions/{raw_token}/validate")
async def validate_session(raw_token: str, db: AsyncSession = Depends(get_db)):
    try:
        tok, browser = await _validate_session_token(db, raw_token)
    except HTTPException as exc:
        await record_log(
            db,
            "AUTH_FAILURE",
            f"Rejected session validation: {exc.detail}",
            level=LogLevel.WARNING,
        )
        raise
    return {
        "valid": True,
        "browser_id": browser.id,
        "expires_at": tok.expires_at,
        "active_connections": tok.active_connections,
        "max_connections": settings.MAX_CONCURRENT_VIEWER_SESSIONS,
    }


@router.websocket("/ws/vnc/{raw_token}")
async def vnc_websocket_proxy(websocket: WebSocket, raw_token: str):
    await websocket.accept(subprotocol="binary")

    async with AsyncSessionLocal() as db:
        try:
            tok, browser = await _validate_session_token(db, raw_token)
            if tok.active_connections >= settings.MAX_CONCURRENT_VIEWER_SESSIONS:
                await websocket.close(code=4008, reason="Concurrent session limit reached")
                return
            tok.active_connections += 1
            tok.last_used_at = utcnow()
            await db.commit()
            ws_port = browser.ws_port
            browser_id = browser.id
            user_id = tok.discord_user_id
            token_id = tok.id
            await record_log(
                db,
                "SESSION_CONNECTED",
                f"Remote browser session connected ({token_id})",
                browser_id=browser_id,
                discord_user_id=user_id,
            )
        except HTTPException as exc:
            await websocket.close(code=4003, reason=exc.detail)
            return

    upstream_url = f"ws://127.0.0.1:{ws_port}"
    try:
        async with websockets.connect(upstream_url, subprotocols=["binary"], max_size=None) as upstream:
            async def client_to_upstream():
                try:
                    while True:
                        data = await websocket.receive_bytes()
                        await upstream.send(data)
                except WebSocketDisconnect:
                    pass

            async def upstream_to_client():
                try:
                    async for msg in upstream:
                        if isinstance(msg, (bytes, bytearray)):
                            await websocket.send_bytes(bytes(msg))
                        else:
                            await websocket.send_text(msg)
                except Exception:
                    pass

            await asyncio.wait(
                [
                    asyncio.create_task(client_to_upstream()),
                    asyncio.create_task(upstream_to_client()),
                ],
                return_when=asyncio.FIRST_COMPLETED,
            )
    except Exception:
        pass
    finally:
        async with AsyncSessionLocal() as db:
            res = await db.execute(select(AccessToken).where(AccessToken.id == token_id))
            t = res.scalar_one_or_none()
            if t and t.active_connections > 0:
                t.active_connections -= 1
                await db.commit()
            await record_log(
                db,
                "SESSION_DISCONNECTED",
                f"Remote browser session disconnected ({token_id})",
                browser_id=browser_id,
                discord_user_id=user_id,
            )

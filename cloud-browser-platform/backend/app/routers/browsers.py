import datetime as dt
import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.models import (
    AccessToken,
    BrowserInstance,
    BrowserLog,
    BrowserState,
    ExtensionRecord,
    LogLevel,
    User,
    utcnow,
)
from app.schemas import (
    AccessLinkOut,
    AccessTokenInfoOut,
    BrowserStatusOut,
    LogEntryOut,
    ResourceMetricsOut,
    UserOut,
    UserSettingsUpdate,
)
from app.security import generate_secure_token, get_current_user
from app.services.browser_runtime import runtime_manager
from app.services.logging_service import record_log
from app.services.monitor import get_browser_resource_metrics

router = APIRouter(prefix="/browsers", tags=["browsers"])
settings = get_settings()


async def _build_status(db: AsyncSession, browser: BrowserInstance) -> BrowserStatusOut:
    cdp_ok = False
    vnc_ok = False
    tabs_count = 0
    if browser.state == BrowserState.ONLINE:
        cdp_ok = await runtime_manager.check_cdp_health(browser.cdp_port)
        vnc_ok = await runtime_manager.check_vnc_health(browser.ws_port)
        if cdp_ok:
            try:
                tabs = await runtime_manager.list_tabs(db, browser)
                tabs_count = len(tabs)
            except Exception:
                tabs_count = len(browser.saved_tabs_json or [])
    else:
        tabs_count = len(browser.saved_tabs_json or [])

    ext_res = await db.execute(
        select(ExtensionRecord).where(ExtensionRecord.browser_id == browser.id)
    )
    ext_count = len(ext_res.scalars().all())

    uptime = 0
    if browser.state == BrowserState.ONLINE and browser.started_at:
        started = browser.started_at
        if started.tzinfo is None:
            started = started.replace(tzinfo=dt.timezone.utc)
        uptime = max(0, int((utcnow() - started).total_seconds()))

    return BrowserStatusOut(
        browser_id=browser.id,
        discord_user_id=browser.discord_user_id,
        state=browser.state.value,
        uptime_seconds=uptime,
        open_tabs_count=tabs_count,
        extensions_count=ext_count,
        crash_count=browser.crash_count,
        last_error=browser.last_error,
        started_at=browser.started_at,
        stopped_at=browser.stopped_at,
        profile_dir=browser.profile_dir,
        chromium_healthy=cdp_ok,
        remote_access_healthy=vnc_ok,
    )


@router.post("/start", response_model=BrowserStatusOut)
async def start_browser(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    browser = await runtime_manager.start_browser(db, user)
    return await _build_status(db, browser)


@router.post("/stop", response_model=BrowserStatusOut)
async def stop_browser(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    if browser.state != BrowserState.ONLINE:
        raise HTTPException(status_code=409, detail=f"Browser is not running (state: {browser.state.value})")
    browser = await runtime_manager.stop_browser(db, browser, reason="user_requested")
    return await _build_status(db, browser)


@router.post("/restart", response_model=BrowserStatusOut)
async def restart_browser(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    browser = await runtime_manager.restart_browser(db, user, browser)
    return await _build_status(db, browser)


@router.get("/status", response_model=BrowserStatusOut)
async def browser_status(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    return await _build_status(db, browser)


@router.post("/open", response_model=AccessLinkOut)
async def generate_access_link(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    if browser.state != BrowserState.ONLINE:
        raise HTTPException(status_code=409, detail="Browser must be ONLINE before opening a remote session")

    raw_token, token_hash = generate_secure_token(32)
    token_id = f"tok_{uuid.uuid4().hex[:12]}"
    expires_at = utcnow() + dt.timedelta(minutes=settings.ACCESS_TOKEN_TTL_MINUTES)

    record = AccessToken(
        id=token_id,
        token_hash=token_hash,
        browser_id=browser.id,
        discord_user_id=user.discord_id,
        expires_at=expires_at,
    )
    db.add(record)
    await db.commit()

    await record_log(
        db,
        "ACCESS_LINK_GENERATED",
        f"Generated private access link ({token_id}) for {browser.id}",
        browser_id=browser.id,
        discord_user_id=user.discord_id,
    )

    access_url = f"{settings.FRONTEND_URL.rstrip('/')}/session/{raw_token}"
    return AccessLinkOut(
        token_id=token_id,
        access_url=access_url,
        expires_at=expires_at,
        browser_id=browser.id,
    )


@router.get("/tokens", response_model=List[AccessTokenInfoOut])
async def list_access_tokens(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    res = await db.execute(
        select(AccessToken)
        .where(AccessToken.discord_user_id == user.discord_id)
        .order_by(desc(AccessToken.created_at))
        .limit(20)
    )
    return [
        AccessTokenInfoOut(
            id=t.id,
            browser_id=t.browser_id,
            expires_at=t.expires_at,
            revoked=t.revoked,
            active_connections=t.active_connections,
            created_at=t.created_at,
            last_used_at=t.last_used_at,
        )
        for t in res.scalars().all()
    ]


@router.post("/tokens/{token_id}/revoke")
async def revoke_access_token(
    token_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    res = await db.execute(
        select(AccessToken).where(
            AccessToken.id == token_id, AccessToken.discord_user_id == user.discord_id
        )
    )
    tok = res.scalar_one_or_none()
    if not tok:
        raise HTTPException(status_code=404, detail="Access token not found")
    tok.revoked = True
    await db.commit()
    await record_log(
        db,
        "ACCESS_TOKEN_REVOKED",
        f"Revoked access token {token_id}",
        browser_id=tok.browser_id,
        discord_user_id=user.discord_id,
    )
    return {"ok": True, "token_id": token_id}


@router.get("/resources", response_model=ResourceMetricsOut)
async def get_resources(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    cdp_ok = await runtime_manager.check_cdp_health(browser.cdp_port)
    vnc_ok = await runtime_manager.check_vnc_health(browser.ws_port)
    open_tabs = 0
    if browser.state == BrowserState.ONLINE and cdp_ok:
        try:
            open_tabs = len(await runtime_manager.list_tabs(db, browser))
        except Exception:
            pass

    tok_res = await db.execute(
        select(AccessToken).where(AccessToken.browser_id == browser.id, AccessToken.revoked == False)  # noqa: E712
    )
    active_conns = sum(t.active_connections for t in tok_res.scalars().all())
    data = get_browser_resource_metrics(browser, user, open_tabs, active_conns, cdp_ok, vnc_ok)
    return ResourceMetricsOut(**data)


@router.get("/logs", response_model=List[LogEntryOut])
async def get_logs(
    level: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(BrowserLog).where(BrowserLog.discord_user_id == user.discord_id)
    if level:
        try:
            lvl = LogLevel(level.upper())
            stmt = stmt.where(BrowserLog.level == lvl)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid log level") from exc
    stmt = stmt.order_by(desc(BrowserLog.created_at)).limit(limit)
    res = await db.execute(stmt)
    return [
        LogEntryOut(
            id=row.id,
            browser_id=row.browser_id,
            level=row.level.value,
            event_type=row.event_type,
            message=row.message,
            details=row.details_json or {},
            created_at=row.created_at,
        )
        for row in res.scalars().all()
    ]


@router.patch("/settings", response_model=UserOut)
async def update_settings(
    body: UserSettingsUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if body.auto_backup_enabled is not None:
        user.auto_backup_enabled = body.auto_backup_enabled
    if body.last_tab_policy is not None:
        user.last_tab_policy = body.last_tab_policy
    if body.max_tabs is not None:
        user.max_tabs = body.max_tabs
    await db.commit()
    await db.refresh(user)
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

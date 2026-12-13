import shutil
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.models import (
    AdminAuditLog,
    BrowserInstance,
    BrowserLog,
    BrowserState,
    SystemPolicy,
    User,
)
from app.schemas import AdminLimitsUpdate, AdminMaintenanceUpdate
from app.security import require_admin
from app.services.browser_runtime import runtime_manager
from app.services.monitor import get_browser_resource_metrics

router = APIRouter(prefix="/admin", tags=["admin"])
settings = get_settings()


async def _audit(
    db: AsyncSession,
    admin: User,
    action: str,
    target_user_id: str | None = None,
    target_browser_id: str | None = None,
    details: dict | None = None,
) -> None:
    db.add(
        AdminAuditLog(
            admin_discord_id=admin.discord_id,
            action=action,
            target_user_id=target_user_id,
            target_browser_id=target_browser_id,
            details_json=details or {},
        )
    )
    await db.commit()


@router.get("/browsers")
async def admin_list_browsers(
    admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    res = await db.execute(select(BrowserInstance))
    browsers = res.scalars().all()
    await _audit(db, admin, "LIST_BROWSERS")
    return [
        {
            "browser_id": b.id,
            "discord_user_id": b.discord_user_id,
            "state": b.state.value,
            "crash_count": b.crash_count,
            "started_at": b.started_at,
            "last_error": b.last_error,
        }
        for b in browsers
    ]


@router.get("/browsers/{browser_id}/inspect")
async def admin_inspect_browser(
    browser_id: str, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    res = await db.execute(select(BrowserInstance).where(BrowserInstance.id == browser_id))
    b = res.scalar_one_or_none()
    if not b:
        raise HTTPException(status_code=404, detail="Browser not found")
    user_res = await db.execute(select(User).where(User.discord_id == b.discord_user_id))
    user = user_res.scalar_one()

    cdp_ok = await runtime_manager.check_cdp_health(b.cdp_port)
    vnc_ok = await runtime_manager.check_vnc_health(b.ws_port)
    metrics = get_browser_resource_metrics(b, user, 0, 0, cdp_ok, vnc_ok)

    await _audit(db, admin, "INSPECT_BROWSER", target_user_id=user.discord_id, target_browser_id=b.id)
    return {
        "browser_id": b.id,
        "discord_user_id": b.discord_user_id,
        "state": b.state.value,
        "crash_count": b.crash_count,
        "last_error": b.last_error,
        "metrics": metrics,
    }


@router.post("/browsers/{browser_id}/stop")
async def admin_stop_browser(
    browser_id: str, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    res = await db.execute(select(BrowserInstance).where(BrowserInstance.id == browser_id))
    b = res.scalar_one_or_none()
    if not b:
        raise HTTPException(status_code=404, detail="Browser not found")
    if b.state == BrowserState.ONLINE:
        await runtime_manager.stop_browser(db, b, reason=f"admin_stop_by_{admin.discord_id}")
    await _audit(db, admin, "STOP_BROWSER", target_user_id=b.discord_user_id, target_browser_id=b.id)
    return {"ok": True, "browser_id": b.id, "state": b.state.value}


@router.post("/browsers/{browser_id}/restart")
async def admin_restart_browser(
    browser_id: str, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    res = await db.execute(select(BrowserInstance).where(BrowserInstance.id == browser_id))
    b = res.scalar_one_or_none()
    if not b:
        raise HTTPException(status_code=404, detail="Browser not found")
    user_res = await db.execute(select(User).where(User.discord_id == b.discord_user_id))
    user = user_res.scalar_one()
    b = await runtime_manager.restart_browser(db, user, b)
    await _audit(db, admin, "RESTART_BROWSER", target_user_id=user.discord_id, target_browser_id=b.id)
    return {"ok": True, "browser_id": b.id, "state": b.state.value}


@router.patch("/users/{discord_id}/limits")
async def admin_update_limits(
    discord_id: str,
    body: AdminLimitsUpdate,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(User).where(User.discord_id == discord_id))
    user = res.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if body.max_ram_mb is not None:
        user.max_ram_mb = body.max_ram_mb
    if body.max_cpu_cores is not None:
        user.max_cpu_cores = body.max_cpu_cores
    if body.max_tabs is not None:
        user.max_tabs = body.max_tabs
    if body.max_storage_mb is not None:
        user.max_storage_mb = body.max_storage_mb
    await db.commit()
    await _audit(
        db,
        admin,
        "UPDATE_USER_LIMITS",
        target_user_id=discord_id,
        details=body.model_dump(exclude_none=True),
    )
    return {"ok": True, "discord_id": discord_id}


@router.get("/users/{discord_id}/inspect")
async def admin_inspect_user(
    discord_id: str, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    res = await db.execute(select(User).where(User.discord_id == discord_id))
    user = res.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    b_res = await db.execute(select(BrowserInstance).where(BrowserInstance.discord_user_id == discord_id))
    b = b_res.scalar_one_or_none()
    await _audit(db, admin, "INSPECT_USER", target_user_id=discord_id)
    return {
        "discord_id": user.discord_id,
        "username": user.username,
        "limits": {
            "max_ram_mb": user.max_ram_mb,
            "max_cpu_cores": user.max_cpu_cores,
            "max_tabs": user.max_tabs,
            "max_storage_mb": user.max_storage_mb,
        },
        "browser_id": b.id if b else None,
        "browser_state": b.state.value if b else None,
    }


@router.get("/system/status")
async def admin_system_status(
    admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    b_res = await db.execute(select(BrowserInstance))
    all_b = b_res.scalars().all()
    online_count = sum(1 for b in all_b if b.state == BrowserState.ONLINE)

    p_res = await db.execute(select(SystemPolicy).where(SystemPolicy.id == 1))
    policy = p_res.scalar_one_or_none()

    disk = shutil.disk_usage(Path(settings.DATA_ROOT)) if Path(settings.DATA_ROOT).exists() else None
    logs_res = await db.execute(select(BrowserLog).order_by(desc(BrowserLog.created_at)).limit(20))

    return {
        "total_browsers": len(all_b),
        "online_browsers": online_count,
        "max_active_browsers": policy.max_active_browsers if policy else settings.MAX_ACTIVE_BROWSERS,
        "maintenance_mode": policy.maintenance_mode if policy else False,
        "maintenance_reason": policy.maintenance_reason if policy else None,
        "volume_free_gb": round(disk.free / (1024**3), 2) if disk else 0.0,
        "recent_events": [
            {"level": l.level.value, "event": l.event_type, "message": l.message, "at": l.created_at}
            for l in logs_res.scalars().all()
        ],
    }


@router.post("/system/maintenance")
async def admin_set_maintenance(
    body: AdminMaintenanceUpdate,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(SystemPolicy).where(SystemPolicy.id == 1))
    policy = res.scalar_one_or_none()
    if not policy:
        policy = SystemPolicy(id=1, max_active_browsers=settings.MAX_ACTIVE_BROWSERS)
        db.add(policy)
    policy.maintenance_mode = body.maintenance_mode
    policy.maintenance_reason = body.reason
    if body.max_active_browsers is not None:
        policy.max_active_browsers = body.max_active_browsers
    await db.commit()
    await _audit(db, admin, "SET_MAINTENANCE", details=body.model_dump())
    return {"ok": True, "maintenance_mode": policy.maintenance_mode, "max_active_browsers": policy.max_active_browsers}

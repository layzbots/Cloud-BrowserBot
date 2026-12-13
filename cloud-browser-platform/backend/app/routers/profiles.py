from pathlib import Path
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import (
    BrowserState,
    ExtensionRecord,
    LogLevel,
    ProfileBackup,
    User,
)
from app.schemas import BackupOut, ProfileInfoOut, ResetProfileRequest, RestoreBackupRequest
from app.security import get_current_user
from app.services.browser_runtime import runtime_manager
from app.services.logging_service import record_log
from app.services.storage import (
    check_profile_integrity,
    create_profile_backup,
    ensure_user_storage,
    get_dir_size_bytes,
    reset_profile_dir,
    restore_profile_backup,
)

router = APIRouter(prefix="/profile", tags=["profile"])


@router.get("/info", response_model=ProfileInfoOut)
async def profile_info(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    paths = ensure_user_storage(user.discord_id)
    used_bytes = get_dir_size_bytes(paths["root"])

    ext_res = await db.execute(select(ExtensionRecord).where(ExtensionRecord.browser_id == browser.id))
    bkp_res = await db.execute(select(ProfileBackup).where(ProfileBackup.discord_user_id == user.discord_id))

    health = "ACTIVE_ONLINE" if browser.state == BrowserState.ONLINE else check_profile_integrity(paths["profile"])

    return ProfileInfoOut(
        profile_id=f"prof_{user.discord_id}",
        discord_user_id=user.discord_id,
        browser_id=browser.id,
        created_at=browser.created_at,
        last_access=browser.started_at or browser.updated_at,
        storage_used_bytes=used_bytes,
        storage_limit_bytes=user.max_storage_mb * 1024 * 1024,
        extension_count=len(ext_res.scalars().all()),
        backup_count=len(bkp_res.scalars().all()),
        profile_health=health,
    )


@router.get("/storage")
async def profile_storage(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await runtime_manager.get_or_create_browser_record(db, user)
    paths = ensure_user_storage(user.discord_id)
    return {
        "profile_bytes": get_dir_size_bytes(paths["profile"]),
        "extensions_bytes": get_dir_size_bytes(paths["extensions"]),
        "backups_bytes": get_dir_size_bytes(paths["backups"]),
        "total_bytes": get_dir_size_bytes(paths["root"]),
        "limit_bytes": user.max_storage_mb * 1024 * 1024,
    }


@router.get("/backups", response_model=List[BackupOut])
async def list_backups(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    res = await db.execute(
        select(ProfileBackup)
        .where(ProfileBackup.discord_user_id == user.discord_id)
        .order_by(desc(ProfileBackup.created_at))
    )
    return [
        BackupOut(
            id=b.id,
            filename=b.filename,
            size_bytes=b.size_bytes,
            sha256=b.sha256,
            notes=b.notes,
            created_at=b.created_at,
        )
        for b in res.scalars().all()
    ]


@router.post("/backup", response_model=BackupOut)
async def create_backup(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    was_online = browser.state == BrowserState.ONLINE
    if was_online:
        await runtime_manager.stop_browser(db, browser, reason="consistent_backup")

    bkp_id, archive_path, size_bytes, sha256 = create_profile_backup(user.discord_id, browser.id, notes="manual")
    rec = ProfileBackup(
        id=bkp_id,
        discord_user_id=user.discord_id,
        browser_id=browser.id,
        filename=archive_path.name,
        file_path=str(archive_path),
        size_bytes=size_bytes,
        sha256=sha256,
        notes="manual",
    )
    db.add(rec)
    await db.commit()
    await db.refresh(rec)

    if was_online:
        await runtime_manager.start_browser(db, user, restore_tabs=browser.saved_tabs_json)

    await record_log(
        db,
        "PROFILE_BACKED_UP",
        f"Created verified profile backup {rec.id} ({size_bytes} bytes)",
        browser_id=browser.id,
        discord_user_id=user.discord_id,
    )
    return BackupOut(
        id=rec.id,
        filename=rec.filename,
        size_bytes=rec.size_bytes,
        sha256=rec.sha256,
        notes=rec.notes,
        created_at=rec.created_at,
    )


@router.post("/restore")
async def restore_backup(
    body: RestoreBackupRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    res = await db.execute(
        select(ProfileBackup).where(
            ProfileBackup.id == body.backup_id, ProfileBackup.discord_user_id == user.discord_id
        )
    )
    backup = res.scalar_one_or_none()
    if not backup:
        raise HTTPException(status_code=404, detail="Backup not found")

    was_online = browser.state == BrowserState.ONLINE
    if was_online:
        await runtime_manager.stop_browser(db, browser, reason="profile_restore")

    # Create a pre-restore recovery point
    rp_id, rp_path, rp_size, rp_sha = create_profile_backup(
        user.discord_id, browser.id, notes="pre_restore_recovery_point"
    )
    db.add(
        ProfileBackup(
            id=rp_id,
            discord_user_id=user.discord_id,
            browser_id=browser.id,
            filename=rp_path.name,
            file_path=str(rp_path),
            size_bytes=rp_size,
            sha256=rp_sha,
            notes="pre_restore_recovery_point",
        )
    )
    await db.commit()

    restore_profile_backup(user.discord_id, Path(backup.file_path), backup.sha256)

    if was_online:
        await runtime_manager.start_browser(db, user, restore_tabs=browser.saved_tabs_json)

    await record_log(
        db,
        "PROFILE_RESTORED",
        f"Restored profile from backup {backup.id} (recovery point: {rp_id})",
        level=LogLevel.WARNING,
        browser_id=browser.id,
        discord_user_id=user.discord_id,
    )
    return {"ok": True, "restored_backup_id": backup.id, "recovery_point_id": rp_id}


@router.post("/reset")
async def reset_profile(
    body: ResetProfileRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not body.confirm:
        raise HTTPException(status_code=400, detail="Explicit confirmation (confirm=true) is required to reset profile")

    browser = await runtime_manager.get_or_create_browser_record(db, user)
    if browser.state == BrowserState.ONLINE:
        await runtime_manager.stop_browser(db, browser, reason="profile_reset")

    reset_profile_dir(user.discord_id)
    browser.saved_tabs_json = ["https://www.google.com"]
    await db.commit()

    await record_log(
        db,
        "PROFILE_RESET",
        f"Reset browser profile for {browser.id}",
        level=LogLevel.WARNING,
        browser_id=browser.id,
        discord_user_id=user.discord_id,
    )
    return {"ok": True, "browser_id": browser.id}

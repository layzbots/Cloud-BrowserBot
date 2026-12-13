import shutil
import tempfile
import uuid
from pathlib import Path
from typing import List

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import BrowserState, ExtensionRecord, LogLevel, User
from app.schemas import ExtensionOut
from app.security import get_current_user
from app.services.browser_runtime import runtime_manager
from app.services.extension_manager import validate_and_extract_extension
from app.services.logging_service import record_log

router = APIRouter(prefix="/extensions", tags=["extensions"])


def _to_out(rec: ExtensionRecord, restart_required: bool = False) -> ExtensionOut:
    return ExtensionOut(
        id=rec.id,
        ext_slug=rec.ext_slug,
        chrome_ext_id=rec.chrome_ext_id,
        name=rec.name,
        version=rec.version,
        manifest_version=rec.manifest_version,
        permissions=rec.permissions_json or [],
        host_permissions=rec.host_permissions_json or [],
        compatibility_state=rec.compatibility_state,
        enabled=rec.enabled,
        install_source=rec.install_source,
        installed_at=rec.installed_at,
        restart_required=restart_required,
    )


@router.get("", response_model=List[ExtensionOut])
async def list_extensions(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    res = await db.execute(
        select(ExtensionRecord).where(ExtensionRecord.browser_id == browser.id)
    )
    return [_to_out(r) for r in res.scalars().all()]


@router.post("/upload", response_model=ExtensionOut)
async def upload_and_install_extension(
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    browser = await runtime_manager.get_or_create_browser_record(db, user)

    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
        tmp_path = Path(tmp.name)
        while chunk := await file.read(1024 * 256):
            tmp.write(chunk)

    try:
        meta, dest_dir, ext_slug = validate_and_extract_extension(
            user.discord_id, tmp_path, file.filename or "extension.zip"
        )
    finally:
        tmp_path.unlink(missing_ok=True)

    ext_id = f"ext_{uuid.uuid4().hex[:10]}"
    rec = ExtensionRecord(
        id=ext_id,
        browser_id=browser.id,
        discord_user_id=user.discord_id,
        ext_slug=ext_slug,
        name=meta["name"],
        version=meta["version"],
        manifest_version=meta["manifest_version"],
        permissions_json=meta["permissions"],
        host_permissions_json=meta["host_permissions"],
        compatibility_state=meta["compatibility_state"],
        enabled=True,
        install_source="zip_upload",
        storage_path=str(dest_dir),
    )
    db.add(rec)
    await db.commit()
    await db.refresh(rec)

    restart_required = browser.state == BrowserState.ONLINE
    await record_log(
        db,
        "EXTENSION_INSTALLED",
        f"Installed extension '{rec.name}' v{rec.version} (MV{rec.manifest_version})",
        browser_id=browser.id,
        discord_user_id=user.discord_id,
        details={"ext_id": rec.id, "restart_required": restart_required},
    )
    return _to_out(rec, restart_required=restart_required)


@router.post("/{ext_id}/enable", response_model=ExtensionOut)
async def enable_extension(
    ext_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    res = await db.execute(
        select(ExtensionRecord).where(
            ExtensionRecord.id == ext_id, ExtensionRecord.discord_user_id == user.discord_id
        )
    )
    rec = res.scalar_one_or_none()
    if not rec:
        raise HTTPException(status_code=404, detail="Extension not found")
    rec.enabled = True
    await db.commit()
    await db.refresh(rec)
    return _to_out(rec, restart_required=(browser.state == BrowserState.ONLINE))


@router.post("/{ext_id}/disable", response_model=ExtensionOut)
async def disable_extension(
    ext_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    res = await db.execute(
        select(ExtensionRecord).where(
            ExtensionRecord.id == ext_id, ExtensionRecord.discord_user_id == user.discord_id
        )
    )
    rec = res.scalar_one_or_none()
    if not rec:
        raise HTTPException(status_code=404, detail="Extension not found")
    rec.enabled = False
    await db.commit()
    await db.refresh(rec)
    return _to_out(rec, restart_required=(browser.state == BrowserState.ONLINE))


@router.delete("/{ext_id}")
async def remove_extension(
    ext_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    browser = await runtime_manager.get_or_create_browser_record(db, user)
    res = await db.execute(
        select(ExtensionRecord).where(
            ExtensionRecord.id == ext_id, ExtensionRecord.discord_user_id == user.discord_id
        )
    )
    rec = res.scalar_one_or_none()
    if not rec:
        raise HTTPException(status_code=404, detail="Extension not found")

    ext_path = Path(rec.storage_path)
    if ext_path.exists():
        shutil.rmtree(ext_path, ignore_errors=True)

    name = rec.name
    await db.delete(rec)
    await db.commit()
    await record_log(
        db,
        "EXTENSION_REMOVED",
        f"Removed extension '{name}' ({ext_id})",
        browser_id=browser.id,
        discord_user_id=user.discord_id,
    )
    return {"ok": True, "removed_id": ext_id, "restart_required": browser.state == BrowserState.ONLINE}


@router.get("/{ext_id}/info", response_model=ExtensionOut)
async def extension_info(
    ext_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    res = await db.execute(
        select(ExtensionRecord).where(
            ExtensionRecord.id == ext_id, ExtensionRecord.discord_user_id == user.discord_id
        )
    )
    rec = res.scalar_one_or_none()
    if not rec:
        raise HTTPException(status_code=404, detail="Extension not found")
    return _to_out(rec)

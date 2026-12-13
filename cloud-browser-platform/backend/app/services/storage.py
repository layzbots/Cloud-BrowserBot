import hashlib
import os
import shutil
import tarfile
import uuid
import datetime as dt
from pathlib import Path
from typing import Tuple

from fastapi import HTTPException
from app.config import get_settings
from app.security import safe_join, validate_discord_id

settings = get_settings()

SUBDIRS = ("profile", "extensions", "backups", "metadata", "logs")


def get_user_browser_root(discord_id: str) -> Path:
    validate_discord_id(discord_id)
    root = Path(settings.DATA_ROOT).resolve()
    return safe_join(root, "users", discord_id, "browser")


def ensure_user_storage(discord_id: str) -> dict[str, Path]:
    browser_root = get_user_browser_root(discord_id)
    paths: dict[str, Path] = {"root": browser_root}
    browser_root.mkdir(parents=True, exist_ok=True)
    os.chmod(browser_root, 0o700)
    for sub in SUBDIRS:
        p = safe_join(browser_root, sub)
        p.mkdir(parents=True, exist_ok=True)
        os.chmod(p, 0o700)
        paths[sub] = p
    return paths


def get_dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for dirpath, _, filenames in os.walk(path):
        for f in filenames:
            fp = Path(dirpath) / f
            try:
                if fp.is_file() and not fp.is_symlink():
                    total += fp.stat().st_size
            except OSError:
                pass
    return total


def check_profile_integrity(profile_dir: Path) -> str:
    if not profile_dir.exists():
        return "MISSING"
    if not os.access(profile_dir, os.R_OK | os.W_OK):
        return "PERMISSION_ERROR"
    # Check for stale Chromium SingletonLock when browser is stopped
    lock_file = profile_dir / "SingletonLock"
    if lock_file.is_symlink() or lock_file.exists():
        return "LOCK_PRESENT"
    return "HEALTHY"


def clear_stale_locks(profile_dir: Path) -> None:
    for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
        p = profile_dir / name
        if p.exists() or p.is_symlink():
            try:
                p.unlink()
            except OSError:
                pass


def compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def create_profile_backup(discord_id: str, browser_id: str, notes: str = "manual") -> Tuple[str, Path, int, str]:
    paths = ensure_user_storage(discord_id)
    profile_dir = paths["profile"]
    backups_dir = paths["backups"]

    backup_id = f"bkp_{uuid.uuid4().hex[:12]}"
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"{browser_id}_{ts}_{backup_id}.tar.gz"
    archive_path = safe_join(backups_dir, filename)

    with tarfile.open(archive_path, "w:gz") as tar:
        tar.add(profile_dir, arcname="profile")

    # Validate archive readability
    with tarfile.open(archive_path, "r:gz") as tar:
        members = tar.getmembers()
        if not members:
            raise HTTPException(status_code=500, detail="Backup archive verification failed: empty")

    size_bytes = archive_path.stat().st_size
    sha256 = compute_sha256(archive_path)
    return backup_id, archive_path, size_bytes, sha256


def restore_profile_backup(discord_id: str, archive_path: Path, expected_sha256: str) -> None:
    if not archive_path.exists():
        raise HTTPException(status_code=404, detail="Backup archive file not found on disk")
    actual_sha = compute_sha256(archive_path)
    if actual_sha != expected_sha256:
        raise HTTPException(status_code=400, detail="Backup integrity check failed (SHA-256 mismatch)")

    paths = ensure_user_storage(discord_id)
    profile_dir = paths["profile"]

    # Validate archive members against path traversal
    with tarfile.open(archive_path, "r:gz") as tar:
        for m in tar.getmembers():
            if m.name.startswith("/") or ".." in Path(m.name).parts:
                raise HTTPException(status_code=400, detail="Unsafe path detected inside backup archive")

        # Replace profile atomically via staging dir
        staging_dir = safe_join(paths["root"], f"restore_staging_{uuid.uuid4().hex[:8]}")
        staging_dir.mkdir(parents=True, exist_ok=True)
        try:
            tar.extractall(path=staging_dir, filter="data")
            extracted_profile = staging_dir / "profile"
            if not extracted_profile.exists():
                raise HTTPException(status_code=400, detail="Backup archive missing profile directory")
            if profile_dir.exists():
                shutil.rmtree(profile_dir)
            shutil.move(str(extracted_profile), str(profile_dir))
            clear_stale_locks(profile_dir)
        finally:
            if staging_dir.exists():
                shutil.rmtree(staging_dir, ignore_errors=True)


def reset_profile_dir(discord_id: str) -> None:
    paths = ensure_user_storage(discord_id)
    profile_dir = paths["profile"]
    if profile_dir.exists():
        shutil.rmtree(profile_dir)
    profile_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(profile_dir, 0o700)

import json
import re
import shutil
import uuid
import zipfile
from pathlib import Path
from typing import Tuple

from fastapi import HTTPException
from app.config import get_settings
from app.security import safe_join
from app.services.storage import ensure_user_storage

settings = get_settings()

DANGEROUS_PERMISSIONS = {"nativeMessaging", "debugger"}
UNSUPPORTED_APIS = {"enterprise.platformKeys", "enterprise.deviceAttributes"}


def validate_and_extract_extension(
    discord_id: str, zip_bytes_path: Path, original_filename: str
) -> Tuple[dict, Path, str]:
    if not original_filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="Only .zip extension packages are supported")

    max_bytes = settings.MAX_EXTENSION_ZIP_MB * 1024 * 1024
    if zip_bytes_path.stat().st_size > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"Extension ZIP exceeds maximum allowed size of {settings.MAX_EXTENSION_ZIP_MB} MB",
        )

    if not zipfile.is_zipfile(zip_bytes_path):
        raise HTTPException(status_code=400, detail="Uploaded file is not a valid ZIP archive")

    paths = ensure_user_storage(discord_id)
    ext_slug = f"ext_{uuid.uuid4().hex[:10]}"
    dest_dir = safe_join(paths["extensions"], ext_slug)
    dest_dir.mkdir(parents=True, exist_ok=True)

    try:
        with zipfile.ZipFile(zip_bytes_path, "r") as zf:
            total_uncompressed = 0
            for info in zf.infolist():
                if info.file_size > max_bytes:
                    raise HTTPException(status_code=400, detail="Extension contains an oversized file")
                total_uncompressed += info.file_size
                if total_uncompressed > max_bytes * 3:
                    raise HTTPException(status_code=400, detail="Extension uncompressed size exceeds limit")
                member_path = Path(info.filename)
                if member_path.is_absolute() or ".." in member_path.parts:
                    raise HTTPException(status_code=400, detail="Unsafe path traversal inside ZIP")

            zf.extractall(dest_dir)

        # Locate manifest.json (either at root or one level deep)
        manifest_path = dest_dir / "manifest.json"
        if not manifest_path.exists():
            subdirs = [p for p in dest_dir.iterdir() if p.is_dir() and not p.name.startswith("__MACOSX")]
            if len(subdirs) == 1 and (subdirs[0] / "manifest.json").exists():
                # Flatten single top-level folder
                inner = subdirs[0]
                for item in inner.iterdir():
                    shutil.move(str(item), str(dest_dir / item.name))
                inner.rmdir()
                manifest_path = dest_dir / "manifest.json"
            else:
                raise HTTPException(status_code=400, detail="manifest.json not found in extension package")

        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid manifest.json: {exc}") from exc

        mv = manifest.get("manifest_version")
        if mv not in (2, 3):
            raise HTTPException(status_code=400, detail=f"Unsupported manifest_version: {mv} (must be 2 or 3)")

        name = str(manifest.get("name", "")).strip()
        version = str(manifest.get("version", "")).strip()
        if not name or not version:
            raise HTTPException(status_code=400, detail="manifest.json must specify 'name' and 'version'")

        # Handle i18n placeholder names like __MSG_appName__
        if name.startswith("__MSG_") and name.endswith("__"):
            name = re.sub(r"[^a-zA-Z0-9 _-]", "", original_filename.rsplit(".", 1)[0]) or ext_slug

        permissions = [str(p) for p in manifest.get("permissions", [])]
        host_permissions = [str(p) for p in manifest.get("host_permissions", [])]

        blocked = set(permissions) & DANGEROUS_PERMISSIONS
        if blocked:
            raise HTTPException(
                status_code=400,
                detail=f"Rejected dangerous permissions: {', '.join(sorted(blocked))}",
            )

        unsupported = set(permissions) & UNSUPPORTED_APIS
        if unsupported:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported extension APIs: {', '.join(sorted(unsupported))}",
            )

        return (
            {
                "name": name[:250],
                "version": version[:60],
                "manifest_version": mv,
                "permissions": permissions,
                "host_permissions": host_permissions,
                "compatibility_state": "COMPATIBLE" if mv == 3 else "MV2_LEGACY",
            },
            dest_dir,
            ext_slug,
        )
    except HTTPException:
        shutil.rmtree(dest_dir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(dest_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail=f"Extension validation failed: {exc}") from exc

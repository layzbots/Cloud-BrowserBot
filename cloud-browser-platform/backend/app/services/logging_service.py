import datetime as dt
import logging
import re
from typing import Any, Optional
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import BrowserLog, LogLevel, utcnow

settings = get_settings()
logger = logging.getLogger("cloud_browser")

SENSITIVE_KEYS = re.compile(
    r"(password|token|secret|cookie|authorization|session_id|api_key|credential)",
    re.IGNORECASE,
)


def redact_dict(data: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for k, v in data.items():
        if SENSITIVE_KEYS.search(k):
            cleaned[k] = "[REDACTED]"
        elif isinstance(v, dict):
            cleaned[k] = redact_dict(v)
        else:
            cleaned[k] = v
    return cleaned


async def record_log(
    db: AsyncSession,
    event_type: str,
    message: str,
    level: LogLevel = LogLevel.INFO,
    browser_id: Optional[str] = None,
    discord_user_id: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
) -> BrowserLog:
    safe_details = redact_dict(details or {})
    entry = BrowserLog(
        browser_id=browser_id,
        discord_user_id=discord_user_id,
        level=level,
        event_type=event_type,
        message=message[:1000],
        details_json=safe_details,
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)

    log_fn = getattr(logger, level.value.lower(), logger.info)
    log_fn("[%s] browser=%s user=%s %s", event_type, browser_id, discord_user_id, message)
    return entry


async def prune_old_logs(db: AsyncSession) -> int:
    cutoff = utcnow() - dt.timedelta(days=settings.LOG_RETENTION_DAYS)
    res = await db.execute(delete(BrowserLog).where(BrowserLog.created_at < cutoff))
    await db.commit()
    return res.rowcount or 0

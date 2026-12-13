import asyncio
from sqlalchemy import select

from app.config import get_settings
from app.database import AsyncSessionLocal
from app.models import BrowserInstance, BrowserState, LogLevel, User
from app.services.browser_runtime import _is_pid_alive, runtime_manager
from app.services.logging_service import prune_old_logs, record_log
from app.services.monitor import get_browser_resource_metrics

settings = get_settings()


async def supervisor_loop(stop_event: asyncio.Event) -> None:
    tick = 0
    while not stop_event.is_set():
        try:
            async with AsyncSessionLocal() as db:
                res = await db.execute(
                    select(BrowserInstance).where(BrowserInstance.state == BrowserState.ONLINE)
                )
                online_browsers = res.scalars().all()

                for browser in online_browsers:
                    user_res = await db.execute(
                        select(User).where(User.discord_id == browser.discord_user_id)
                    )
                    user = user_res.scalar_one_or_none()
                    if not user:
                        continue

                    pid_ok = _is_pid_alive(browser.chromium_pid)
                    cdp_ok = await runtime_manager.check_cdp_health(browser.cdp_port)
                    vnc_ok = await runtime_manager.check_vnc_health(browser.ws_port)

                    if not (pid_ok and cdp_ok and vnc_ok):
                        await record_log(
                            db,
                            "BROWSER_CRASH_DETECTED",
                            f"Detected unhealthy browser {browser.id} (pid={pid_ok}, cdp={cdp_ok}, vnc={vnc_ok})",
                            level=LogLevel.ERROR,
                            browser_id=browser.id,
                            discord_user_id=user.discord_id,
                        )
                        if browser.crash_count >= settings.MAX_CRASH_RESTARTS:
                            await runtime_manager.stop_browser(db, browser, reason="max_crash_restarts_exceeded")
                            browser.state = BrowserState.ERROR
                            browser.last_error = (
                                f"Stopped after {settings.MAX_CRASH_RESTARTS} consecutive crash recoveries"
                            )
                            await db.commit()
                            continue

                        browser.state = BrowserState.RECOVERING
                        browser.crash_count += 1
                        await db.commit()

                        backoff = min(2 ** browser.crash_count, 30)
                        await asyncio.sleep(backoff)

                        try:
                            await runtime_manager.stop_browser(db, browser, reason="crash_recovery_cleanup")
                            await runtime_manager.start_browser(
                                db, user, restore_tabs=browser.saved_tabs_json
                            )
                            await record_log(
                                db,
                                "BROWSER_RECOVERED",
                                f"Successfully recovered browser {browser.id} (attempt {browser.crash_count})",
                                level=LogLevel.WARNING,
                                browser_id=browser.id,
                                discord_user_id=user.discord_id,
                            )
                        except Exception as exc:
                            await record_log(
                                db,
                                "BROWSER_RECOVERY_FAILED",
                                f"Recovery failed for {browser.id}: {exc}",
                                level=LogLevel.CRITICAL,
                                browser_id=browser.id,
                                discord_user_id=user.discord_id,
                            )
                        continue

                    # Enforce per-user RAM limit
                    metrics = get_browser_resource_metrics(browser, user, 0, 0, cdp_ok, vnc_ok)
                    if metrics["ram_mb"] > user.max_ram_mb * 1.15:
                        await record_log(
                            db,
                            "RESOURCE_LIMIT_EXCEEDED",
                            f"Browser {browser.id} exceeded RAM limit ({metrics['ram_mb']} MB > {user.max_ram_mb} MB); stopping safely",
                            level=LogLevel.CRITICAL,
                            browser_id=browser.id,
                            discord_user_id=user.discord_id,
                        )
                        await runtime_manager.stop_browser(db, browser, reason="ram_limit_exceeded")

                tick += 1
                if tick % 360 == 0:  # Prune old logs roughly hourly
                    await prune_old_logs(db)

        except Exception:
            pass

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=settings.SUPERVISOR_INTERVAL_SECONDS)
        except asyncio.TimeoutError:
            pass

import asyncio
import os
import secrets
import shutil
import signal
import socket
import subprocess
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import httpx
import psutil
from fastapi import HTTPException
from playwright.async_api import Browser, BrowserContext, Page, Playwright, async_playwright
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import (
    BrowserInstance,
    BrowserState,
    ExtensionRecord,
    LogLevel,
    SystemPolicy,
    User,
    utcnow,
)
from app.services.logging_service import record_log
from app.services.storage import clear_stale_locks, ensure_user_storage

settings = get_settings()


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _find_free_display(start: int = 100) -> int:
    for d in range(start, start + 200):
        lock_file = Path(f"/tmp/.X{d}-lock")
        if not lock_file.exists():
            return d
    return start + 201


def _is_pid_alive(pid: Optional[int]) -> bool:
    if not pid:
        return False
    try:
        p = psutil.Process(pid)
        return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return False


def _terminate_pid(pid: Optional[int], timeout: float = 5.0) -> None:
    if not pid:
        return
    try:
        proc = psutil.Process(pid)
        children = proc.children(recursive=True)
        for c in children:
            try:
                c.terminate()
            except psutil.NoSuchProcess:
                pass
        proc.terminate()
        gone, alive = psutil.wait_procs([proc] + children, timeout=timeout)
        for p in alive:
            try:
                p.kill()
            except psutil.NoSuchProcess:
                pass
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        pass


def _find_chromium_binary() -> str:
    for candidate in ("chromium", "chromium-browser", "google-chrome"):
        path = shutil.which(candidate)
        if path:
            return path
    # Fallback to Playwright's bundled chromium if present
    pw_root = Path.home() / ".cache" / "ms-playwright"
    if pw_root.exists():
        for exe in pw_root.rglob("chrome"):
            if exe.is_file() and os.access(exe, os.X_OK):
                return str(exe)
    raise RuntimeError("Chromium binary not found in container")


@dataclass
class ActiveRuntime:
    browser_id: str
    playwright: Optional[Playwright] = None
    pw_browser: Optional[Browser] = None
    context: Optional[BrowserContext] = None
    page_ids: Dict[int, str] = field(default_factory=dict)  # id(Page) -> stable tab_id
    active_tab_id: Optional[str] = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class BrowserRuntimeManager:
    def __init__(self) -> None:
        self._runtimes: Dict[str, ActiveRuntime] = {}
        self._global_lock = asyncio.Lock()

    def get_runtime(self, browser_id: str) -> Optional[ActiveRuntime]:
        return self._runtimes.get(browser_id)

    async def _connect_cdp(self, browser_id: str, cdp_port: int) -> ActiveRuntime:
        rt = self._runtimes.get(browser_id) or ActiveRuntime(browser_id=browser_id)
        if rt.pw_browser and rt.pw_browser.is_connected():
            return rt

        pw = await async_playwright().start()
        try:
            pw_browser = await pw.chromium.connect_over_cdp(f"http://127.0.0.1:{cdp_port}")
            contexts = pw_browser.contexts
            context = contexts[0] if contexts else await pw_browser.new_context()
            rt.playwright = pw
            rt.pw_browser = pw_browser
            rt.context = context
            self._runtimes[browser_id] = rt
            return rt
        except Exception:
            await pw.stop()
            raise

    async def _disconnect_cdp(self, browser_id: str) -> None:
        rt = self._runtimes.pop(browser_id, None)
        if not rt:
            return
        try:
            if rt.pw_browser:
                await rt.pw_browser.close()
        except Exception:
            pass
        try:
            if rt.playwright:
                await rt.playwright.stop()
        except Exception:
            pass

    async def check_cdp_health(self, cdp_port: Optional[int]) -> bool:
        if not cdp_port:
            return False
        try:
            async with httpx.AsyncClient(timeout=2.5) as client:
                r = await client.get(f"http://127.0.0.1:{cdp_port}/json/version")
                return r.status_code == 200
        except Exception:
            return False

    async def check_vnc_health(self, ws_port: Optional[int]) -> bool:
        if not ws_port:
            return False
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection("127.0.0.1", ws_port), timeout=2.0
            )
            writer.close()
            await writer.wait_closed()
            return True
        except Exception:
            return False

    async def get_or_create_browser_record(self, db: AsyncSession, user: User) -> BrowserInstance:
        res = await db.execute(
            select(BrowserInstance).where(BrowserInstance.discord_user_id == user.discord_id)
        )
        browser = res.scalar_one_or_none()
        if browser:
            return browser

        paths = ensure_user_storage(user.discord_id)
        # Generate readable unique Browser ID like CB-1024
        short_num = int(uuid.uuid4().int % 9000) + 1000
        browser_id = f"CB-{short_num}"
        # Ensure uniqueness
        while (await db.execute(select(BrowserInstance).where(BrowserInstance.id == browser_id))).scalar_one_or_none():
            short_num = int(uuid.uuid4().int % 9000) + 1000
            browser_id = f"CB-{short_num}"

        browser = BrowserInstance(
            id=browser_id,
            discord_user_id=user.discord_id,
            state=BrowserState.CREATED,
            profile_dir=str(paths["profile"]),
            saved_tabs_json=["https://www.google.com"],
            config_json={"viewport": {"width": 1280, "height": 800}},
        )
        db.add(browser)
        await db.commit()
        await db.refresh(browser)
        await record_log(
            db,
            "BROWSER_CREATED",
            f"Provisioned browser {browser.id} with isolated profile",
            browser_id=browser.id,
            discord_user_id=user.discord_id,
        )
        return browser

    async def start_browser(
        self, db: AsyncSession, user: User, restore_tabs: Optional[List[str]] = None
    ) -> BrowserInstance:
        async with self._global_lock:
            # Check maintenance mode and global capacity
            policy_res = await db.execute(select(SystemPolicy).where(SystemPolicy.id == 1))
            policy = policy_res.scalar_one_or_none()
            max_active = policy.max_active_browsers if policy else settings.MAX_ACTIVE_BROWSERS
            if policy and policy.maintenance_mode and not user.is_admin:
                raise HTTPException(
                    status_code=503,
                    detail=f"Platform is in maintenance mode: {policy.maintenance_reason or 'Scheduled maintenance'}",
                )

            browser = await self.get_or_create_browser_record(db, user)

            if browser.state == BrowserState.ONLINE and _is_pid_alive(browser.chromium_pid):
                return browser

            active_res = await db.execute(
                select(BrowserInstance).where(BrowserInstance.state == BrowserState.ONLINE)
            )
            active_count = len(active_res.scalars().all())
            if active_count >= max_active:
                raise HTTPException(
                    status_code=429,
                    detail=f"Server capacity limit reached ({active_count}/{max_active} active browsers). Please try again later.",
                )

            browser.state = BrowserState.STARTING
            browser.last_error = None
            await db.commit()

            paths = ensure_user_storage(user.discord_id)
            profile_dir = paths["profile"]
            clear_stale_locks(profile_dir)

            # Gather enabled extensions
            ext_res = await db.execute(
                select(ExtensionRecord).where(
                    ExtensionRecord.browser_id == browser.id,
                    ExtensionRecord.enabled == True,  # noqa: E712
                )
            )
            enabled_exts = [e.storage_path for e in ext_res.scalars().all() if Path(e.storage_path).exists()]

            display_num = _find_free_display(100)
            cdp_port = _find_free_port()
            vnc_port = _find_free_port()
            ws_port = _find_free_port()
            display_str = f":{display_num}"

            env = os.environ.copy()
            env["DISPLAY"] = display_str

            xvfb_proc = vnc_proc = ws_proc = chrome_proc = fluxbox_proc = None
            try:
                # 1. Start Xvfb
                xvfb_proc = subprocess.Popen(
                    ["Xvfb", display_str, "-screen", "0", "1280x800x24", "-ac", "+extension", "RANDR"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                await asyncio.sleep(0.5)

                # 2. Start Fluxbox lightweight window manager
                fluxbox_proc = subprocess.Popen(
                    ["fluxbox"],
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )

                # 3. Start Chromium with isolated profile & CDP
                chromium_bin = _find_chromium_binary()
                chrome_args = [
                    chromium_bin,
                    f"--user-data-dir={profile_dir}",
                    f"--remote-debugging-port={cdp_port}",
                    "--remote-debugging-address=127.0.0.1",
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--window-size=1280,800",
                    "--window-position=0,0",
                    "--start-maximized",
                ]
                if enabled_exts:
                    joined = ",".join(enabled_exts)
                    chrome_args.append(f"--load-extension={joined}")

                tabs_to_open = restore_tabs or browser.saved_tabs_json or ["https://www.google.com"]
                chrome_args.extend(tabs_to_open[: user.max_tabs])

                chrome_proc = subprocess.Popen(
                    chrome_args,
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )

                # 4. Start x11vnc bound strictly to 127.0.0.1 (no external raw VNC exposure)
                vnc_proc = subprocess.Popen(
                    [
                        "x11vnc",
                        "-display",
                        display_str,
                        "-rfbport",
                        str(vnc_port),
                        "-listen",
                        "127.0.0.1",
                        "-forever",
                        "-shared",
                        "-nopw",
                        "-quiet",
                    ],
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )

                # 5. Start websockify bound strictly to 127.0.0.1
                ws_proc = subprocess.Popen(
                    ["websockify", f"127.0.0.1:{ws_port}", f"127.0.0.1:{vnc_port}"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )

                # 6. Verify both Chromium CDP and VNC/websockify health before marking ONLINE
                cdp_ok = False
                vnc_ok = False
                for _ in range(20):
                    await asyncio.sleep(0.5)
                    cdp_ok = await self.check_cdp_health(cdp_port)
                    vnc_ok = await self.check_vnc_health(ws_port)
                    if cdp_ok and vnc_ok:
                        break

                if not cdp_ok or not vnc_ok:
                    raise RuntimeError(
                        f"Health verification failed (chromium_cdp={cdp_ok}, remote_gateway={vnc_ok})"
                    )

                await self._connect_cdp(browser.id, cdp_port)

                browser.chromium_pid = chrome_proc.pid
                browser.xvfb_pid = xvfb_proc.pid
                browser.vnc_pid = vnc_proc.pid
                browser.websockify_pid = ws_proc.pid
                browser.display_num = display_num
                browser.cdp_port = cdp_port
                browser.vnc_port = vnc_port
                browser.ws_port = ws_port
                browser.state = BrowserState.ONLINE
                browser.started_at = utcnow()
                browser.stopped_at = None
                browser.last_error = None
                await db.commit()
                await db.refresh(browser)

                await record_log(
                    db,
                    "BROWSER_STARTED",
                    f"Browser {browser.id} started and verified ONLINE",
                    browser_id=browser.id,
                    discord_user_id=user.discord_id,
                    details={"tabs_restored": len(tabs_to_open), "extensions_loaded": len(enabled_exts)},
                )
                return browser

            except Exception as exc:
                for p in (chrome_proc, ws_proc, vnc_proc, fluxbox_proc, xvfb_proc):
                    if p:
                        _terminate_pid(p.pid)
                browser.state = BrowserState.ERROR
                browser.last_error = str(exc)
                browser.chromium_pid = None
                browser.xvfb_pid = None
                browser.vnc_pid = None
                browser.websockify_pid = None
                await db.commit()
                await record_log(
                    db,
                    "BROWSER_START_FAILED",
                    f"Failed to start browser {browser.id}: {exc}",
                    level=LogLevel.ERROR,
                    browser_id=browser.id,
                    discord_user_id=user.discord_id,
                )
                raise HTTPException(status_code=500, detail=f"Browser failed to start: {exc}") from exc

    async def stop_browser(self, db: AsyncSession, browser: BrowserInstance, reason: str = "user_requested") -> BrowserInstance:
        browser.state = BrowserState.STOPPING
        await db.commit()

        # Save current open tabs before closing
        try:
            tabs = await self.list_tabs(db, browser)
            if tabs:
                browser.saved_tabs_json = [t["url"] for t in tabs if t.get("url")]
        except Exception:
            pass

        await self._disconnect_cdp(browser.id)

        # Terminate Chromium gracefully first so profile flushes cleanly
        _terminate_pid(browser.chromium_pid, timeout=6.0)
        _terminate_pid(browser.websockify_pid, timeout=2.0)
        _terminate_pid(browser.vnc_pid, timeout=2.0)
        _terminate_pid(browser.xvfb_pid, timeout=2.0)

        clear_stale_locks(Path(browser.profile_dir))

        browser.chromium_pid = None
        browser.xvfb_pid = None
        browser.vnc_pid = None
        browser.websockify_pid = None
        browser.cdp_port = None
        browser.vnc_port = None
        browser.ws_port = None
        browser.display_num = None
        browser.state = BrowserState.STOPPED
        browser.stopped_at = utcnow()
        await db.commit()
        await db.refresh(browser)

        await record_log(
            db,
            "BROWSER_STOPPED",
            f"Browser {browser.id} stopped ({reason}); persistent profile preserved",
            browser_id=browser.id,
            discord_user_id=browser.discord_user_id,
        )
        return browser

    async def restart_browser(self, db: AsyncSession, user: User, browser: BrowserInstance) -> BrowserInstance:
        saved_urls: List[str] = []
        if browser.state == BrowserState.ONLINE:
            try:
                tabs = await self.list_tabs(db, browser)
                saved_urls = [t["url"] for t in tabs if t.get("url")]
            except Exception:
                saved_urls = browser.saved_tabs_json or ["https://www.google.com"]
            browser.state = BrowserState.RESTARTING
            await db.commit()
            await self.stop_browser(db, browser, reason="restart")
        else:
            saved_urls = browser.saved_tabs_json or ["https://www.google.com"]

        restarted = await self.start_browser(db, user, restore_tabs=saved_urls)
        await record_log(
            db,
            "BROWSER_RESTARTED",
            f"Browser {restarted.id} restarted with persistent profile",
            browser_id=restarted.id,
            discord_user_id=user.discord_id,
        )
        return restarted

    async def _get_context(self, browser: BrowserInstance) -> tuple[ActiveRuntime, BrowserContext]:
        if browser.state != BrowserState.ONLINE or not browser.cdp_port:
            raise HTTPException(status_code=409, detail="Browser is not ONLINE")
        rt = await self._connect_cdp(browser.id, browser.cdp_port)
        if not rt.context:
            raise HTTPException(status_code=500, detail="Browser context unavailable")
        return rt, rt.context

    def _assign_tab_id(self, rt: ActiveRuntime, page: Page) -> str:
        key = id(page)
        if key not in rt.page_ids:
            rt.page_ids[key] = f"tab_{len(rt.page_ids) + 1}_{uuid.uuid4().hex[:4]}"
        return rt.page_ids[key]

    def _find_page_by_tab_id(self, rt: ActiveRuntime, context: BrowserContext, tab_id: str) -> Page:
        for p in context.pages:
            if self._assign_tab_id(rt, p) == tab_id:
                return p
        raise HTTPException(status_code=404, detail=f"Tab '{tab_id}' not found")

    async def list_tabs(self, db: AsyncSession, browser: BrowserInstance) -> List[dict]:
        rt, context = await self._get_context(browser)
        pages = [p for p in context.pages if not p.is_closed()]
        if not pages:
            return []
        if not rt.active_tab_id or not any(self._assign_tab_id(rt, p) == rt.active_tab_id for p in pages):
            rt.active_tab_id = self._assign_tab_id(rt, pages[0])

        result = []
        for p in pages:
            tid = self._assign_tab_id(rt, p)
            try:
                title = await p.title()
            except Exception:
                title = "New Tab"
            result.append(
                {
                    "tab_id": tid,
                    "browser_id": browser.id,
                    "title": title or "Untitled",
                    "url": p.url or "about:blank",
                    "active": tid == rt.active_tab_id,
                    "loading": False,
                }
            )
        return result

    async def new_tab(self, db: AsyncSession, user: User, browser: BrowserInstance, url: Optional[str] = None) -> dict:
        rt, context = await self._get_context(browser)
        pages = [p for p in context.pages if not p.is_closed()]
        if len(pages) >= user.max_tabs:
            raise HTTPException(status_code=400, detail=f"Tab limit reached ({user.max_tabs} max tabs)")

        page = await context.new_page()
        tid = self._assign_tab_id(rt, page)
        rt.active_tab_id = tid
        target_url = url or "https://www.google.com"
        if target_url:
            if not target_url.startswith(("http://", "https://", "about:")):
                target_url = "https://" + target_url
            try:
                await page.goto(target_url, wait_until="domcontentloaded", timeout=15000)
            except Exception as exc:
                await record_log(
                    db,
                    "TAB_NAVIGATION_ERROR",
                    f"Navigation error in {tid}: {exc}",
                    level=LogLevel.WARNING,
                    browser_id=browser.id,
                    discord_user_id=user.discord_id,
                )
        await page.bring_to_front()
        await record_log(
            db,
            "TAB_CREATED",
            f"Created tab {tid} ({page.url})",
            browser_id=browser.id,
            discord_user_id=user.discord_id,
        )
        return {
            "tab_id": tid,
            "browser_id": browser.id,
            "title": (await page.title()) or "New Tab",
            "url": page.url,
            "active": True,
            "loading": False,
        }

    async def close_tab(self, db: AsyncSession, user: User, browser: BrowserInstance, tab_id: str) -> None:
        rt, context = await self._get_context(browser)
        pages = [p for p in context.pages if not p.is_closed()]
        if len(pages) <= 1 and user.last_tab_policy == "block":
            raise HTTPException(status_code=400, detail="Cannot close the last open tab (tab policy: block)")
        page = self._find_page_by_tab_id(rt, context, tab_id)
        await page.close()
        rt.page_ids.pop(id(page), None)
        remaining = [p for p in context.pages if not p.is_closed()]
        rt.active_tab_id = self._assign_tab_id(rt, remaining[0]) if remaining else None
        await record_log(
            db,
            "TAB_CLOSED",
            f"Closed tab {tab_id}",
            browser_id=browser.id,
            discord_user_id=user.discord_id,
        )

    async def switch_tab(self, db: AsyncSession, browser: BrowserInstance, tab_id: str) -> dict:
        rt, context = await self._get_context(browser)
        page = self._find_page_by_tab_id(rt, context, tab_id)
        await page.bring_to_front()
        rt.active_tab_id = tab_id
        return {
            "tab_id": tab_id,
            "browser_id": browser.id,
            "title": (await page.title()) or "Untitled",
            "url": page.url,
            "active": True,
            "loading": False,
        }

    async def navigate_tab(
        self,
        db: AsyncSession,
        user: User,
        browser: BrowserInstance,
        url: str,
        tab_id: Optional[str] = None,
        new_tab: bool = False,
    ) -> dict:
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        if new_tab:
            return await self.new_tab(db, user, browser, url=url)

        rt, context = await self._get_context(browser)
        target_id = tab_id or rt.active_tab_id
        pages = [p for p in context.pages if not p.is_closed()]
        if not pages:
            return await self.new_tab(db, user, browser, url=url)
        page = self._find_page_by_tab_id(rt, context, target_id) if target_id else pages[0]
        tid = self._assign_tab_id(rt, page)
        await page.goto(url, wait_until="domcontentloaded", timeout=20000)
        await page.bring_to_front()
        rt.active_tab_id = tid
        await record_log(
            db,
            "TAB_NAVIGATED",
            f"Navigated tab {tid} to {page.url}",
            browser_id=browser.id,
            discord_user_id=user.discord_id,
        )
        return {
            "tab_id": tid,
            "browser_id": browser.id,
            "title": (await page.title()) or "Untitled",
            "url": page.url,
            "active": True,
            "loading": False,
        }

    async def tab_action(self, db: AsyncSession, browser: BrowserInstance, tab_id: str, action: str) -> dict:
        rt, context = await self._get_context(browser)
        page = self._find_page_by_tab_id(rt, context, tab_id)
        if action == "back":
            await page.go_back(wait_until="domcontentloaded", timeout=10000)
        elif action == "forward":
            await page.go_forward(wait_until="domcontentloaded", timeout=10000)
        elif action == "reload":
            await page.reload(wait_until="domcontentloaded", timeout=15000)
        elif action == "stop":
            await page.evaluate("window.stop()")
        return {
            "tab_id": tab_id,
            "browser_id": browser.id,
            "title": (await page.title()) or "Untitled",
            "url": page.url,
            "active": tid == rt.active_tab_id if (tid := tab_id) else False,
            "loading": False,
        }


runtime_manager = BrowserRuntimeManager()

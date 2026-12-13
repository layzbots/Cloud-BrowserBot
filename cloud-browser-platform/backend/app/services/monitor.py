import shutil
from pathlib import Path
import psutil

from app.config import get_settings
from app.models import BrowserInstance, User
from app.services.storage import ensure_user_storage, get_dir_size_bytes

settings = get_settings()


def _collect_process_tree_stats(root_pid: int | None) -> tuple[float, float, int]:
    if not root_pid:
        return 0.0, 0.0, 0
    try:
        parent = psutil.Process(root_pid)
        if not parent.is_running() or parent.status() == psutil.STATUS_ZOMBIE:
            return 0.0, 0.0, 0
        procs = [parent] + parent.children(recursive=True)
        total_cpu = 0.0
        total_rss = 0
        alive_count = 0
        for p in procs:
            try:
                if p.is_running() and p.status() != psutil.STATUS_ZOMBIE:
                    total_cpu += p.cpu_percent(interval=0.05)
                    total_rss += p.memory_info().rss
                    alive_count += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return round(total_cpu, 2), round(total_rss / (1024 * 1024), 2), alive_count
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return 0.0, 0.0, 0


def get_browser_resource_metrics(
    browser: BrowserInstance,
    user: User,
    open_tabs: int,
    active_connections: int,
    chromium_healthy: bool,
    remote_gateway_healthy: bool,
) -> dict:
    cpu_pct, ram_mb, proc_count = _collect_process_tree_stats(browser.chromium_pid)

    paths = ensure_user_storage(user.discord_id)
    profile_bytes = get_dir_size_bytes(paths["profile"])
    ext_bytes = get_dir_size_bytes(paths["extensions"])

    data_root = Path(settings.DATA_ROOT)
    vol_used_pct = 0.0
    if data_root.exists():
        usage = shutil.disk_usage(data_root)
        vol_used_pct = round((usage.used / usage.total) * 100, 2) if usage.total else 0.0

    return {
        "browser_id": browser.id,
        "state": browser.state.value,
        "cpu_percent": cpu_pct,
        "ram_mb": ram_mb,
        "ram_limit_mb": user.max_ram_mb,
        "process_count": proc_count,
        "chromium_healthy": chromium_healthy,
        "remote_gateway_healthy": remote_gateway_healthy,
        "profile_storage_mb": round(profile_bytes / (1024 * 1024), 2),
        "extension_storage_mb": round(ext_bytes / (1024 * 1024), 2),
        "volume_used_percent": vol_used_pct,
        "open_tabs": open_tabs,
        "active_connections": active_connections,
    }

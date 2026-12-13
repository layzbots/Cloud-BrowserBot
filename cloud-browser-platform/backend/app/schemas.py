import datetime as dt
from typing import Any, List, Optional
from pydantic import BaseModel, Field


class UserOut(BaseModel):
    discord_id: str
    username: str
    avatar: Optional[str] = None
    is_admin: bool
    max_ram_mb: int
    max_cpu_cores: float
    max_tabs: int
    max_storage_mb: int
    auto_backup_enabled: bool
    last_tab_policy: str


class BrowserStatusOut(BaseModel):
    browser_id: str
    discord_user_id: str
    state: str
    uptime_seconds: int
    open_tabs_count: int
    extensions_count: int
    crash_count: int
    last_error: Optional[str] = None
    started_at: Optional[dt.datetime] = None
    stopped_at: Optional[dt.datetime] = None
    profile_dir: str
    chromium_healthy: bool
    remote_access_healthy: bool


class AccessLinkOut(BaseModel):
    token_id: str
    access_url: str
    expires_at: dt.datetime
    browser_id: str


class AccessTokenInfoOut(BaseModel):
    id: str
    browser_id: str
    expires_at: dt.datetime
    revoked: bool
    active_connections: int
    created_at: dt.datetime
    last_used_at: Optional[dt.datetime] = None


class TabOut(BaseModel):
    tab_id: str
    browser_id: str
    title: str
    url: str
    active: bool
    loading: bool = False
    created_at: Optional[str] = None


class NewTabRequest(BaseModel):
    url: Optional[str] = None


class NavigateRequest(BaseModel):
    url: str
    tab_id: Optional[str] = None
    new_tab: bool = False


class TabActionRequest(BaseModel):
    action: str = Field(..., pattern="^(back|forward|reload|stop)$")


class ExtensionOut(BaseModel):
    id: str
    ext_slug: str
    chrome_ext_id: Optional[str] = None
    name: str
    version: str
    manifest_version: int
    permissions: List[str]
    host_permissions: List[str]
    compatibility_state: str
    enabled: bool
    install_source: str
    installed_at: dt.datetime
    restart_required: bool = False


class ProfileInfoOut(BaseModel):
    profile_id: str
    discord_user_id: str
    browser_id: str
    created_at: dt.datetime
    last_access: Optional[dt.datetime] = None
    storage_used_bytes: int
    storage_limit_bytes: int
    extension_count: int
    backup_count: int
    profile_health: str


class BackupOut(BaseModel):
    id: str
    filename: str
    size_bytes: int
    sha256: str
    notes: Optional[str] = None
    created_at: dt.datetime


class RestoreBackupRequest(BaseModel):
    backup_id: str


class ResetProfileRequest(BaseModel):
    confirm: bool = False


class ResourceMetricsOut(BaseModel):
    browser_id: str
    state: str
    cpu_percent: float
    ram_mb: float
    ram_limit_mb: int
    process_count: int
    chromium_healthy: bool
    remote_gateway_healthy: bool
    profile_storage_mb: float
    extension_storage_mb: float
    volume_used_percent: float
    open_tabs: int
    active_connections: int


class LogEntryOut(BaseModel):
    id: int
    browser_id: Optional[str]
    level: str
    event_type: str
    message: str
    details: dict[str, Any] = {}
    created_at: dt.datetime


class UserSettingsUpdate(BaseModel):
    auto_backup_enabled: Optional[bool] = None
    last_tab_policy: Optional[str] = Field(None, pattern="^(block|allow)$")
    max_tabs: Optional[int] = Field(None, ge=1, le=50)


class AdminLimitsUpdate(BaseModel):
    max_ram_mb: Optional[int] = Field(None, ge=256, le=8192)
    max_cpu_cores: Optional[float] = Field(None, ge=0.25, le=8.0)
    max_tabs: Optional[int] = Field(None, ge=1, le=100)
    max_storage_mb: Optional[int] = Field(None, ge=256, le=20480)


class AdminMaintenanceUpdate(BaseModel):
    maintenance_mode: bool
    reason: Optional[str] = None
    max_active_browsers: Optional[int] = Field(None, ge=1, le=100)

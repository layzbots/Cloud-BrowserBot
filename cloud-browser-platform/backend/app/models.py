import datetime as dt
import enum
from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    JSON,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


class BrowserState(str, enum.Enum):
    CREATED = "CREATED"
    STARTING = "STARTING"
    ONLINE = "ONLINE"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    RESTARTING = "RESTARTING"
    RECOVERING = "RECOVERING"
    ERROR = "ERROR"


class LogLevel(str, enum.Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class User(Base):
    __tablename__ = "users"

    discord_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    username: Mapped[str] = mapped_column(String(128), default="DiscordUser")
    avatar: Mapped[str | None] = mapped_column(String(256), nullable=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)

    # Per-user configurable resource limits
    max_ram_mb: Mapped[int] = mapped_column(Integer, default=1536)
    max_cpu_cores: Mapped[float] = mapped_column(Float, default=1.0)
    max_tabs: Mapped[int] = mapped_column(Integer, default=20)
    max_storage_mb: Mapped[int] = mapped_column(Integer, default=2048)

    # Preferences
    auto_backup_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_tab_policy: Mapped[str] = mapped_column(String(32), default="block")  # block | allow
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    browser: Mapped["BrowserInstance | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )


class BrowserInstance(Base):
    __tablename__ = "browser_instances"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # e.g. CB-1024
    discord_user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.discord_id", ondelete="CASCADE"), unique=True, index=True
    )
    state: Mapped[BrowserState] = mapped_column(
        Enum(BrowserState), default=BrowserState.CREATED, index=True
    )

    # Runtime process & local-only port mappings (never exposed publicly)
    chromium_pid: Mapped[int | None] = mapped_column(Integer, nullable=True)
    xvfb_pid: Mapped[int | None] = mapped_column(Integer, nullable=True)
    vnc_pid: Mapped[int | None] = mapped_column(Integer, nullable=True)
    websockify_pid: Mapped[int | None] = mapped_column(Integer, nullable=True)
    display_num: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cdp_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    vnc_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ws_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    vnc_password_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)

    profile_dir: Mapped[str] = mapped_column(String(512))
    saved_tabs_json: Mapped[list] = mapped_column(JSON, default=list)
    config_json: Mapped[dict] = mapped_column(JSON, default=dict)

    crash_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    stopped_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    user: Mapped["User"] = relationship(back_populates="browser")
    tokens: Mapped[list["AccessToken"]] = relationship(
        back_populates="browser", cascade="all, delete-orphan"
    )
    extensions: Mapped[list["ExtensionRecord"]] = relationship(
        back_populates="browser", cascade="all, delete-orphan"
    )


class AccessToken(Base):
    __tablename__ = "access_tokens"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    browser_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("browser_instances.id", ondelete="CASCADE"), index=True
    )
    discord_user_id: Mapped[str] = mapped_column(String(64), index=True)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    active_connections: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_used_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    browser: Mapped["BrowserInstance"] = relationship(back_populates="tokens")


class ExtensionRecord(Base):
    __tablename__ = "extensions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    browser_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("browser_instances.id", ondelete="CASCADE"), index=True
    )
    discord_user_id: Mapped[str] = mapped_column(String(64), index=True)
    ext_slug: Mapped[str] = mapped_column(String(128))
    chrome_ext_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    name: Mapped[str] = mapped_column(String(256))
    version: Mapped[str] = mapped_column(String(64))
    manifest_version: Mapped[int] = mapped_column(Integer)
    permissions_json: Mapped[list] = mapped_column(JSON, default=list)
    host_permissions_json: Mapped[list] = mapped_column(JSON, default=list)
    compatibility_state: Mapped[str] = mapped_column(String(64), default="COMPATIBLE")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    install_source: Mapped[str] = mapped_column(String(64), default="zip_upload")
    storage_path: Mapped[str] = mapped_column(String(512))
    installed_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    browser: Mapped["BrowserInstance"] = relationship(back_populates="extensions")


class ProfileBackup(Base):
    __tablename__ = "profile_backups"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    discord_user_id: Mapped[str] = mapped_column(String(64), index=True)
    browser_id: Mapped[str] = mapped_column(String(32), index=True)
    filename: Mapped[str] = mapped_column(String(256))
    file_path: Mapped[str] = mapped_column(String(512))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    notes: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BrowserLog(Base):
    __tablename__ = "browser_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    browser_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    discord_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    level: Mapped[LogLevel] = mapped_column(Enum(LogLevel), default=LogLevel.INFO, index=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    message: Mapped[str] = mapped_column(Text)
    details_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class SystemPolicy(Base):
    __tablename__ = "system_policy"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    maintenance_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    maintenance_reason: Mapped[str | None] = mapped_column(String(256), nullable=True)
    max_active_browsers: Mapped[int] = mapped_column(Integer, default=10)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class AdminAuditLog(Base):
    __tablename__ = "admin_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    admin_discord_id: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(128))
    target_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_browser_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    details_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

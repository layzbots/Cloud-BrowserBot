# Cloud Browser Platform (24/7 Railway + Discord Bot + Web Dashboard)

A production-ready, multi-user **24/7 Cloud Browser Platform** where Discord users provision and control dedicated, persistent Chromium instances hosted on **Railway**, stream real interactive desktop sessions via **Xvfb + x11vnc + websockify (noVNC)**, manage tabs and validated Chrome extensions via **Playwright CDP**, and monitor/control everything through a **Discord Bot** (`discord.py`) and a **React + Vite + Tailwind CSS Dashboard** (Vercel).

---

## Architecture

```
Discord User ──► Discord Bot (discord.py) ──► FastAPI Backend (Railway)
                                                    │
Web User ──────► React Dashboard (Vercel) ──────────┼──► SQLite / PostgreSQL (SQLAlchemy)
                 └─ /session/:token (noVNC RFB) ────┼──► Authenticated WS Proxy (/ws/vnc/:token)
                                                    │
                                                    ▼
                                        Per-User Isolated Runtime
                                        ├─ Xvfb (:100+) + Fluxbox
                                        ├─ Chromium (--user-data-dir, --remote-debugging-port)
                                        ├─ x11vnc (127.0.0.1 only, per-instance password)
                                        ├─ websockify (127.0.0.1 only)
                                        └─ Persistent Volume (/data/users/{discord_id}/browser/)
```

### Key Guarantees
- **24/7 Persistence**: Browsers run inside the Railway container independently of the user's phone or PC. Disconnecting from the viewer does not stop Chromium.
- **No Fake/Screenshot Browsers**: Real Chromium windows rendered in Xvfb and streamed interactively over RFB/noVNC WebSockets.
- **Strict Isolation**: Every user gets `/data/users/{discord_id}/browser/{profile,extensions,backups,metadata,logs}` with path-traversal protection and `0700` permissions.
- **Security**: Raw VNC and CDP ports are bound exclusively to `127.0.0.1`. External access is only permitted through `/ws/vnc/{token}` after validating the SHA-256 hashed, expiring, revocable access token.

---

## Extension Compatibility & Restrictions
- **Supported**: Manifest V2 and Manifest V3 unpacked/ZIP Chrome extensions that do not rely on blocked enterprise/native APIs.
- **Blocked Dangerous APIs**: `nativeMessaging`, `debugger`, and arbitrary install scripts are rejected during ZIP validation.
- **Manifest V3 Service Workers**: Per Chromium's MV3 architecture, background service workers may sleep when idle and are **not** guaranteed to execute continuously 24/7.
- **Restart Requirement**: Enabling, disabling, or installing a new extension updates Chromium's `--load-extension` launch arguments and requires a controlled browser restart (handled automatically or flagged clearly to the user).

---

## Quick Start

### 1. Environment Variables
Copy `.env.example` to `.env` and fill in your Discord application credentials and secrets:
```bash
cp .env.example .env
```

### 2. Local Development with Docker Compose
```bash
docker compose up --build
```
- Backend API: `http://localhost:8000` (Swagger docs: `http://localhost:8000/docs`)
- Frontend Dashboard: `http://localhost:5173`
- Discord Bot: Connects automatically using `DISCORD_BOT_TOKEN`

### 3. Deploying Backend + Bot on Railway
1. Create a Railway project and attach a **Persistent Volume** mounted at `/data`.
2. Deploy the root `Dockerfile` for the Backend service (expose port `8000`).
3. Deploy a second Railway service from `bot/` using `python main.py` (pointing `BACKEND_URL` to the backend's private or public Railway URL).
4. Set `DATABASE_URL=sqlite+aiosqlite:////data/cloud_browser.db` (or swap to `postgresql+asyncpg://...` when scaling).

### 4. Deploying Frontend on Vercel
1. Import the `frontend/` directory in Vercel.
2. Set `VITE_API_BASE_URL` to your Railway Backend HTTPS URL (e.g. `https://api.browser.example.com`).
3. Set `FRONTEND_URL` on the Railway Backend to your Vercel URL (e.g. `https://browser.example.com`).

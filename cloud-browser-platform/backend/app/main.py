import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database import init_db
from app.routers import admin, auth, browsers, extensions, profiles, tabs, vnc_ws
from app.services.supervisor import supervisor_loop

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)

settings = get_settings()
_stop_event = asyncio.Event()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    sup_task = asyncio.create_task(supervisor_loop(_stop_event))
    try:
        yield
    finally:
        _stop_event.set()
        sup_task.cancel()
        try:
            await sup_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="Cloud Browser Platform API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL, "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(browsers.router)
app.include_router(tabs.router)
app.include_router(extensions.router)
app.include_router(profiles.router)
app.include_router(admin.router)
app.include_router(vnc_ws.router)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "cloud-browser-backend"}

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import init_db
from app.routes import admin, ask, auth, chat, health, matches, predictions, push, simulate, ws
from app.seed import ensure_seed_data
from app.services.redis_bus import RedisBus
from app.services.simulator import simulator
from app.services.ws_manager import manager

logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("krikbuzz.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_runtime()
    if settings.AUTO_CREATE_TABLES:
        init_db()
    ensure_seed_data()

    bus = RedisBus(manager)
    manager.set_bus(bus)
    await bus.start()
    app.state.redis_bus = bus

    await simulator.startup()
    logger.info(
        "Krikbuzz Live backend started (db=%s, simulator=%s, redis=%s)",
        settings.DATABASE_URL.split("://", 1)[0],
        settings.SIMULATOR_ENABLED,
        bool(settings.REDIS_URL),
    )
    yield
    await simulator.shutdown()
    await manager.close_all()
    await bus.stop()
    manager.set_bus(None)
    logger.info("Krikbuzz Live backend stopped")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=settings.ALLOWED_ORIGIN_REGEX.strip() or None,
    allow_credentials=settings.cors_origins != ["*"] or bool(settings.ALLOWED_ORIGIN_REGEX.strip()),
    allow_methods=[m.strip() for m in settings.ALLOWED_METHODS.split(",")] if settings.ALLOWED_METHODS else ["*"],
    allow_headers=[h.strip() for h in settings.ALLOWED_HEADERS.split(",")] if settings.ALLOWED_HEADERS else ["*"],
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    response = await call_next(request)
    logger.debug("%s %s -> %s", request.method, request.url.path, response.status_code)
    return response


@app.get("/")
def root():
    return {"name": "Krikbuzz Live API", "status": "ok", "docs": "/docs"}


app.include_router(health.router)
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(matches.router)
app.include_router(predictions.router)
app.include_router(push.router)
app.include_router(chat.router)
app.include_router(ask.router)
app.include_router(simulate.router)
app.include_router(ws.router)

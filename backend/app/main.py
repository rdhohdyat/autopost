"""FastAPI application entry point for IG Autopost backend."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import setup_logging
from app.db.bootstrap import bootstrap_database
from app.routers import (
    calendar,
    events,
    jobs,
    logs,
    media,
    scheduler as scheduler_router,
    schedules,
    settings,
    system,
    videos,
    watch_folders,
)
from app.services.event_bus import event_bus
from app.services.publisher import recover_stale_jobs
from app.services.scheduler import scheduler
from app.services.watcher import folder_watcher

logger = setup_logging()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    event_bus.reset()
    bootstrap_database()
    recover_stale_jobs()
    if os.getenv("DISABLE_FOLDER_WATCHER", "false").strip().lower() != "true":
        folder_watcher.start(run_startup_scan=True)
    auto_start = os.getenv("AUTO_START_SCHEDULER", "false").strip().lower() == "true"
    if auto_start:
        scheduler.start_loop()
    logger.info("IG Autopost API backend siap digunakan (SQLite WAL + FolderWatcher + SSE).")
    yield
    event_bus.shutdown()
    folder_watcher.stop()
    scheduler.stop_loop()
    logger.info("IG Autopost API backend dimatikan.")


app = FastAPI(
    title="IG Autopost API",
    description="Backend API untuk penjadwalan dan auto-posting Instagram Reels.",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(system.router, prefix="/api")
app.include_router(events.router, prefix="/api")
app.include_router(calendar.router, prefix="/api")
app.include_router(jobs.router, prefix="/api")
app.include_router(watch_folders.router, prefix="/api")
app.include_router(videos.router, prefix="/api")
app.include_router(schedules.router, prefix="/api")
app.include_router(media.router, prefix="/api")
app.include_router(scheduler_router.router, prefix="/api")
app.include_router(settings.router, prefix="/api")
app.include_router(logs.router, prefix="/api")


@app.get("/")
def root():
    return {
        "name": "IG Autopost Backend",
        "docs": "/docs",
        "health": "/api/health",
    }

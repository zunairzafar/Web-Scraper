import socketio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from loguru import logger

from config import settings
from database import init_db, close_db


# ── Socket.IO setup ───────────────────────────────────────────────────────────
# async_mode="asgi" lets it run inside FastAPI without a separate server
sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins="*"
)


# ── Lifespan — runs on startup and shutdown ───────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("WebMind starting up...")
    await init_db()
    yield
    # Shutdown
    await close_db()
    logger.info("WebMind shut down cleanly")


# ── FastAPI app ───────────────────────────────────────────────────────────────
app = FastAPI(
    title="WebMind API",
    description="Autonomous AI Browser Agent Platform",
    version="0.1.0",
    lifespan=lifespan,
)

# Mount Socket.IO inside FastAPI
socket_app = socketio.ASGIApp(sio, other_asgi_app=app)


# ── Health check ──────────────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {"status": "ok", "environment": settings.environment}


# ── Socket.IO events ──────────────────────────────────────────────────────────
@sio.event
async def connect(sid, environ):
    logger.info(f"Client connected: {sid}")

@sio.event
async def disconnect(sid):
    logger.info(f"Client disconnected: {sid}")
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware

from src.api.routes import auth, chat, documents, sessions
from src.core.config import (
    API_CORS_ORIGINS,
    API_TITLE,
    API_VERSION,
    JWT_SECRET,
    setup_logging,
)
from src.core.health import inspect
from src.core.tracing import setup_tracing, shutdown_tracing
from src.db import qdrant, redis, storage
from src.temporal.client import close_shared_client

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging(console=True)
    if not JWT_SECRET:
        raise RuntimeError("JWT_SECRET is not set; the API cannot issue tokens")

    setup_tracing("quire-api")
    await storage.ensure_bucket()
    await qdrant.ensure_collection()
    log.info("api ready")
    yield
    await close_shared_client()
    await redis.close()
    shutdown_tracing()


app = FastAPI(title=API_TITLE, version=API_VERSION, lifespan=lifespan)

if API_CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=API_CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(auth.router, prefix="/api/v1")
app.include_router(documents.router, prefix="/api/v1")
app.include_router(sessions.router, prefix="/api/v1")
app.include_router(chat.router, prefix="/api/v1")

@app.get("/health", tags=["meta"])
async def health() -> dict:
    return {"status": "ok", "version": API_VERSION}


@app.get("/health/ready", tags=["meta"])
async def ready(response: Response) -> dict:
    report = await inspect()
    if not report.healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"version": API_VERSION, **report.as_dict()}
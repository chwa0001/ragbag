"""FastAPI application entry point."""

import logging
import uvicorn

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.api.rate_limit import limiter
from app.api.routes import router
from app.config import settings
from app.db.session import init_db

BUILD_DIR = Path(__file__).parent / "backend" / "build"

logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Initialize the database schema on startup."""
    await init_db()
    yield


app = FastAPI(
    title="Scan2Plan RAG Chatbot",
    description="A local RAG chatbot powered by Ollama, LangChain, and ChromaDB",
    version="0.1.0",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RateLimitExceeded)
async def rate_limit_exceeded_handler(
    request: Request,
    exc: RateLimitExceeded,
) -> JSONResponse:
    """Handle rate limit exceeded errors with a proper 429 response."""

    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content={"detail": "Rate limit exceeded. Please try again later."},
    )


app.include_router(router, prefix="/api/v1")

# Serve the built frontend as static files and provide an SPA fallback so that
# react-router deep links resolve to index.html in both local verification
# (uvicorn only) and production (nginx proxying to uvicorn).
if (BUILD_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(BUILD_DIR / "assets")), name="assets")


@app.get("/health")
async def health_check() -> dict[str, str]:
    """Simple health check endpoint."""

    return {"status": "healthy"}


@app.get("/{full_path:path}")
async def spa_fallback(full_path: str) -> FileResponse:
    """Serve a built static file, or fall back to index.html for SPA routes."""

    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not found")
    target = BUILD_DIR / full_path
    if full_path and target.is_file():
        return FileResponse(target)
    index = BUILD_DIR / "index.html"
    if index.exists():
        return FileResponse(index)
    raise HTTPException(
        status_code=404,
        detail="Not found; run 'npm run build' in frontend/ to build the static app.",
    )


logger.info("FastAPI application initialized on %s:%d", settings.host, settings.port)
if not settings.rag_api_key:
    logger.warning("RAG_API_KEY is not set; API authentication is disabled.")

if __name__ == "__main__":
    uvicorn.run(
    "main:app",
    host="0.0.0.0",
    port=8000,
    reload=True
    )

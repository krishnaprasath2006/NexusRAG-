import asyncio
import logging
import re
import uuid
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router
from app.api.recovery import router as recovery_router
from app.api.local_launch import router as launch_router
from app.api.guest import router as guest_router
from app.api.owner_setup import router as owner_setup_router
from app.core.config import settings
from app.db.session import SessionLocal
from app.db.migration_state import schema_status
from app.ingestion.worker import recover_interrupted_jobs, worker_loop

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("nexusrag.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.validate_secrets()
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.faiss_index_dir.mkdir(parents=True, exist_ok=True)
    settings.model_cache_dir.mkdir(parents=True, exist_ok=True)
    # Never accept a partial or outdated schema; this can silently break logout persistence.
    with SessionLocal() as db:
        current_schema, revision, expected = schema_status(db)
        if not current_schema:
            raise RuntimeError(
                f"Database revision is {revision or 'missing'}, but code expects {expected}. "
                "Back up the SQLite database, stop NexusRAG, then run "
                "'python -m alembic -c backend/alembic.ini upgrade head' from the repository root."
            )
    recover_interrupted_jobs()
    worker = asyncio.create_task(worker_loop(), name="nexusrag-index-worker")
    _app.state.worker = worker
    try:
        yield
    finally:
        worker.cancel()
        try:
            await worker
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="NexusRAG Edge AI", version="0.1.0", lifespan=lifespan,
    docs_url=None if settings.serve_frontend else "/docs",
    redoc_url=None if settings.serve_frontend else "/redoc",
    openapi_url=None if settings.serve_frontend else "/openapi.json",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token", "X-Request-ID"],
)


_LOCAL_HOST = re.compile(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?", re.I)
_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")


def security_headers(request: Request, response):
    response.headers["X-Request-ID"] = getattr(request.state, "request_id", "unknown")
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if settings.serve_frontend:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
    return response


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    supplied = request.headers.get("x-request-id", "")
    request.state.request_id = supplied if _REQUEST_ID.fullmatch(supplied) else str(uuid.uuid4())
    hosts = request.headers.getlist("host")
    # DNS-rebinding defense: the local service must not serve arbitrary Host names.
    test_host = request.client and request.client.host == "testclient" and hosts == ["testserver"]
    if len(hosts) != 1 or (not test_host and not _LOCAL_HOST.fullmatch(hosts[0])):
        return security_headers(request, JSONResponse(
            status_code=400, content={"detail": {"code": "invalid_host", "message": "Use the localhost application address."}},
        ))
    return security_headers(request, await call_next(request))


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, _exc: RequestValidationError):
    request_id = getattr(request.state, "request_id", "unknown")
    return JSONResponse(
        status_code=422,
        content={"detail": {"code": "invalid_request", "message": "Check the submitted fields and try again."}, "request_id": request_id},
    )


@app.exception_handler(Exception)
async def internal_error_handler(request: Request, _exc: Exception):
    request_id = getattr(request.state, "request_id", "unknown")
    logger.error("Unhandled request error request_id=%s method=%s", request_id, request.method)
    return security_headers(request, JSONResponse(
        status_code=500,
        content={"detail": {"code": "internal_error", "message": "The request could not be completed."}, "request_id": request_id},
    ))


app.include_router(router)
app.include_router(recovery_router)
app.include_router(launch_router)
app.include_router(guest_router)
app.include_router(owner_setup_router)


def mount_frontend(application: FastAPI, directory: Path):
    """Serve compiled UI only; API routes must be registered first."""
    if not (directory / "index.html").is_file():
        raise RuntimeError("Frontend build missing. Run npm.cmd run build from frontend.")
    application.mount("/", StaticFiles(directory=directory, html=True), name="frontend")


if settings.serve_frontend:
    mount_frontend(app, Path(__file__).resolve().parents[2] / "frontend" / "dist")
else:
    @app.get("/")
    def root():
        return {"name": "NexusRAG Edge AI", "docs": "/docs", "health": "/api/v1/health/live"}

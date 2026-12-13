import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import router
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


app = FastAPI(title="NexusRAG Edge AI", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token", "X-Request-ID"],
)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["Cache-Control"] = "no-store"
    return response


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
    return JSONResponse(
        status_code=500,
        content={"detail": {"code": "internal_error", "message": "The request could not be completed."}, "request_id": request_id},
    )


app.include_router(router)


@app.get("/")
def root():
    return {"name": "NexusRAG Edge AI", "docs": "/docs", "health": "/api/v1/health/live"}

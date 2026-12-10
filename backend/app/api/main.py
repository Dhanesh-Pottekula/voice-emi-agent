import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

from app.api.dependencies import get_db_session
from app.api.routers import borrowers, calls, evals, installments
from app.config import get_settings
from app.db.engine import AsyncSessionFactory, engine, init_db
from app.db.seed import seed_database
from app.domain.exceptions import DomainError
from app.services.worker_manager import VoiceWorkerProcessManager


@asynccontextmanager
async def lifespan(fastapi_app: FastAPI):
    settings = get_settings()
    await init_db()
    async with AsyncSessionFactory() as session:
        await seed_database(session, force_reset=False)

    worker_manager: VoiceWorkerProcessManager | None = None
    if settings.auto_start_voice_worker:
        worker_manager = VoiceWorkerProcessManager(
            mode=settings.voice_worker_mode,
            shutdown_timeout_sec=settings.voice_worker_shutdown_timeout_sec,
        )
        worker_manager.start()

    fastapi_app.state.worker_manager = worker_manager
    try:
        yield
    finally:
        if worker_manager is not None:
            await worker_manager.stop()
        await engine.dispose()


app = FastAPI(title="Lumen Finance EMI Voice Agent API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(DomainError)
async def domain_error_handler(_request: Request, exc: DomainError) -> JSONResponse:
    logger.warning("DomainError %s (%s): %s", exc.code, exc.status_code, exc.message)
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "details": exc.details,
            }
        },
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled API error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": str(exc),
                "details": {},
            }
        },
    )


app.include_router(borrowers.router, prefix="/api/v1")
app.include_router(installments.router, prefix="/api/v1")
app.include_router(calls.router, prefix="/api/v1")
app.include_router(evals.router, prefix="/api/v1")


@app.get("/api/v1/health")
async def health_check(request: Request) -> dict[str, Any]:
    wm: VoiceWorkerProcessManager | None = getattr(
        request.app.state, "worker_manager", None
    )
    return {
        "status": "ok",
        "worker_running": bool(wm and wm.is_running),
        "worker_pid": wm.pid if wm else None,
    }


@app.post("/api/v1/admin/reset-seed")
async def reset_seed(
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    await seed_database(session, force_reset=True)
    return {"status": "reset"}

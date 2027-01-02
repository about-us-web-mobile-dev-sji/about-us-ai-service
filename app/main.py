import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.document.infrastructure.api.routers.resources_router import (
    router as resources_router,
)
from app.chat.infrastructure.api.routers.search_router import router as search_router
from app.document.infrastructure.api.routers.local_upload_router import (
    router as local_upload_router,
)
from app.chat.infrastructure.api.routers.chat_router import router as chat_router
from app.document.infrastructure.worker import (
    run_indexing_supervisor,
    validate_worker_settings,
)
from app.shared.infrastructure.settings import get_settings

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    engine = create_async_engine(
        settings.sqlalchemy_database_url, pool_pre_ping=True
    )
    application.state.session_factory = async_sessionmaker(
        engine, expire_on_commit=False
    )
    worker_task: asyncio.Task[None] | None = None
    try:
        if settings.run_worker_in_api:
            validate_worker_settings(settings)
            logger.info("Starting document indexing worker in the API process")
            worker_task = asyncio.create_task(
                run_indexing_supervisor(application.state.session_factory, settings),
                name="document-indexing-worker",
            )
        yield
    finally:
        try:
            if worker_task is not None:
                worker_task.cancel()
                with suppress(asyncio.CancelledError):
                    await worker_task
        finally:
            await engine.dispose()


app = FastAPI(lifespan=lifespan)
app.include_router(resources_router)
app.include_router(local_upload_router)
app.include_router(chat_router)
app.include_router(search_router)


@app.get("/health", include_in_schema=False)
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/models", include_in_schema=False)
async def openai_compatible_models_probe() -> dict[str, object]:
    """Réponse inerte aux sondes locales 'compatible OpenAI' (évite un 404)."""
    return {"object": "list", "data": []}

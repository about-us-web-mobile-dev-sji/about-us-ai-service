from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.document.infrastructure.api.routers.resources_router import (
    router as resources_router,
)
from app.document.infrastructure.api.routers.local_upload_router import (
    router as local_upload_router,
)
from app.chat.infrastructure.api.routers.chat_router import router as chat_router
from app.shared.infrastructure.settings import get_settings


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    engine = create_async_engine(
        settings.sqlalchemy_database_url, pool_pre_ping=True
    )
    application.state.session_factory = async_sessionmaker(
        engine, expire_on_commit=False
    )
    try:
        yield
    finally:
        await engine.dispose()


app = FastAPI(lifespan=lifespan)
app.include_router(resources_router)
app.include_router(local_upload_router)
app.include_router(chat_router)


@app.get("/test", include_in_schema=False)
async def test_page() -> FileResponse:
    return FileResponse(
        Path(__file__).resolve().parent.parent / "test.html",
        media_type="text/html",
    )


@app.get("/test2", include_in_schema=False)
async def local_test_page() -> FileResponse:
    return FileResponse(
        Path(__file__).resolve().parent.parent / "test2.html",
        media_type="text/html",
    )


@app.get("/test-chat", include_in_schema=False)
async def chat_test_page() -> FileResponse:
    return FileResponse(
        Path(__file__).resolve().parent.parent / "test_chat.html",
        media_type="text/html",
    )

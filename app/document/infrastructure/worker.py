import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.document.application.use_cases.commands.index_resource.index_resource import (
    IndexResource,
)
from app.document.domain.services.source_url_policy import SourceUrlPolicy
from app.document.infrastructure.download.http_file_downloader import HttpFileDownloader
from app.document.infrastructure.download.local_file_downloader import (
    LocalFileDownloader,
)
from app.document.infrastructure.download.resource_file_downloader import (
    ResourceFileDownloader,
)
from app.document.infrastructure.embedding.gemini_embedder import GeminiEmbedder
from app.document.infrastructure.extraction.document_text_extractor import (
    DocumentTextExtractor,
)
from app.document.infrastructure.ocr.gemini_ocr_engine import GeminiOcrEngine
from app.document.infrastructure.persistence.orm.sqlalchemy_passage_index import (
    SqlAlchemyPassageIndex,
)
from app.document.infrastructure.persistence.orm.sqlalchemy_indexing_request_repository import (
    SqlAlchemyIndexingRequestRepository,
)
from app.document.infrastructure.persistence.orm.sqlalchemy_unit_of_work import (
    SqlAlchemyUnitOfWork,
)
from app.shared.infrastructure.settings import DatabaseSettings, get_database_settings

logger = logging.getLogger(__name__)
POLL_INTERVAL_SECONDS = 2
WORKER_RESTART_DELAY_SECONDS = 5


def validate_worker_settings(settings: DatabaseSettings) -> None:
    if not settings.allowed_source_hosts and not settings.allow_local_test_auth:
        raise ValueError(
            "Set APP_SUPABASE_URL (its host is the only one documents may be "
            "downloaded from) before starting the indexing worker"
        )

    if settings.gemini_api_key is None:
        raise ValueError("Set APP_GEMINI_API_KEY before starting the indexing worker")


async def run_indexing_loop(
    session_factory: async_sessionmaker[AsyncSession],
    settings: DatabaseSettings,
) -> None:
    """Boucle d'indexation réutilisable par le worker standalone et l'API embarquée.

    Le session_factory est fourni par l'appelant : l'API embarquée partage ainsi
    son pool de connexions au lieu d'en ouvrir un second.
    """
    validate_worker_settings(settings)
    assert settings.gemini_api_key is not None

    downloader = ResourceFileDownloader(
        HttpFileDownloader(SourceUrlPolicy(settings.allowed_source_hosts)),
        LocalFileDownloader(settings.local_test_upload_dir),
        allow_local_uploads=settings.allow_local_test_auth,
    )
    ocr = GeminiOcrEngine(settings.gemini_api_key.get_secret_value(), settings.ocr_model)
    extractor = DocumentTextExtractor(ocr)
    embedder = GeminiEmbedder(
        settings.gemini_api_key.get_secret_value(), settings.embedding_model
    )

    try:
        # Une clé invalide ou un modèle inconnu fait échouer le démarrage, pas les documents.
        await embedder.embed(["test"])
        logger.info("Resource indexing worker started")
        while True:
            async with session_factory() as session:
                use_case = IndexResource(
                    inbox=SqlAlchemyIndexingRequestRepository(session),
                    unit_of_work=SqlAlchemyUnitOfWork(session),
                    downloader=downloader,
                    extractor=extractor,
                    index=SqlAlchemyPassageIndex(session),
                    embedder=embedder,
                )
                processed = await use_case.execute()
            if not processed:
                await asyncio.sleep(POLL_INTERVAL_SECONDS)
    finally:
        await downloader.aclose()
        await embedder.aclose()
        await ocr.aclose()


async def run_indexing_supervisor(
    session_factory: async_sessionmaker[AsyncSession],
    settings: DatabaseSettings,
) -> None:
    while True:
        try:
            await run_indexing_loop(session_factory, settings)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "Resource indexing worker stopped unexpectedly; restarting in %s seconds",
                WORKER_RESTART_DELAY_SECONDS,
            )
            await asyncio.sleep(WORKER_RESTART_DELAY_SECONDS)


async def run_worker() -> None:
    settings = get_database_settings()
    validate_worker_settings(settings)
    engine = create_async_engine(
        settings.sqlalchemy_database_url, pool_pre_ping=True
    )
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        await run_indexing_supervisor(session_factory, settings)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_worker())

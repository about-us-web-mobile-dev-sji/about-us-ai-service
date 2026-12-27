import logging
import mimetypes
from urllib.parse import urlsplit

from app.document.domain.entities.indexing_request import IndexingRequest
from app.document.domain.exceptions.indexing_errors import (
    NoTextExtracted,
    PermanentIndexingError,
    UnsupportedFileType,
)
from app.document.domain.ports.embedder import Embedder
from app.document.domain.ports.file_downloader import FileDownloader
from app.document.domain.ports.passage_index import PassageIndex
from app.document.domain.ports.text_extractor import TextExtractor
from app.document.domain.repositories.indexing_request_repository import (
    IndexingRequestRepository,
)
from app.document.domain.repositories.unit_of_work import UnitOfWork
from app.document.domain.services.chunker import to_passages

logger = logging.getLogger(__name__)


class IndexResource:
    def __init__(
        self,
        inbox: IndexingRequestRepository,
        unit_of_work: UnitOfWork,
        downloader: FileDownloader,
        extractor: TextExtractor,
        index: PassageIndex,
        embedder: Embedder,
    ) -> None:
        self._inbox = inbox
        self._unit_of_work = unit_of_work
        self._downloader = downloader
        self._extractor = extractor
        self._index = index
        self._embedder = embedder

    async def execute(self) -> bool:
        """Traite une demande d'indexation. Renvoie False s'il n'y en avait aucune."""
        request = await self._inbox.claim_next_pending()
        if request is None:
            await self._unit_of_work.commit()
            return False

        await self._unit_of_work.commit()

        try:
            mime_type = self._mime_type(request)
            version = request.document_version
            content = await self._downloader.download(request.source_url)
            pages = await self._extractor.extract(content, mime_type)
            passages = to_passages(request.resource_id, request.espace_id, version, pages)
            if not passages:
                raise NoTextExtracted(
                    f"No text could be extracted from resource {request.resource_id} "
                    "(no native text, and OCR found none)"
                )
            embeddings = await self._embedder.embed([p.text for p in passages])
            await self._index.replace(request, version, len(pages), passages, embeddings)
            await self._inbox.mark_processed(request.id)
            await self._unit_of_work.commit()
        except PermanentIndexingError as error:
            logger.warning("Resource indexing failed for request %s: %s", request.id, error)
            await self._fail(request, error, retry=False)
        except Exception as error:
            logger.exception("Resource indexing failed for request %s", request.id)
            await self._fail(request, error, retry=True)
        return True

    @staticmethod
    def _mime_type(request: IndexingRequest) -> str:
        # Le type vient de NestJS ; à défaut, on le déduit de l'extension du lien.
        path = urlsplit(request.source_url).path  # sans les paramètres (jeton)
        mime_type = request.mime_type or mimetypes.guess_type(path)[0]
        if mime_type is None:
            raise UnsupportedFileType(f"Unknown file type: {path}")
        return mime_type

    async def _fail(
        self, request: IndexingRequest, error: Exception, *, retry: bool
    ) -> None:
        await self._unit_of_work.rollback()
        await self._inbox.mark_failed(request.id, str(error), retry=retry)
        await self._unit_of_work.commit()

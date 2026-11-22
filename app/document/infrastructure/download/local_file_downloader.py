import asyncio
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from app.document.domain.exceptions.indexing_errors import PermanentIndexingError
from app.document.domain.ports.file_downloader import FileDownloader
from app.document.infrastructure.download.http_file_downloader import (
    MAX_DOWNLOAD_BYTES,
)


class LocalFileDownloader(FileDownloader):
    def __init__(self, root: Path, *, max_bytes: int = MAX_DOWNLOAD_BYTES) -> None:
        self._root = root.expanduser().resolve()
        self._max_bytes = max_bytes

    async def download(self, source: str) -> bytes:
        parts = urlsplit(source)
        try:
            file_id = UUID(parts.path.removeprefix("/"))
        except ValueError as error:
            raise PermanentIndexingError("Local upload reference is invalid") from error

        if (
            parts.scheme != "local"
            or parts.netloc
            or parts.path.count("/") != 1
            or parts.query
            or parts.fragment
        ):
            raise PermanentIndexingError("Local upload reference is invalid")

        path = (self._root / str(file_id)).resolve()
        try:
            path.relative_to(self._root)
        except ValueError as error:
            raise PermanentIndexingError("Local upload path is invalid") from error
        if not path.is_file():
            raise PermanentIndexingError("Local uploaded file is missing")

        content = await asyncio.to_thread(path.read_bytes)
        if len(content) > self._max_bytes:
            raise PermanentIndexingError(
                f"The file is larger than {self._max_bytes // (1024 * 1024)} MB"
            )
        return content

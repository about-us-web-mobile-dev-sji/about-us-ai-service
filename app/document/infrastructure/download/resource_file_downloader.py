from urllib.parse import urlsplit

from app.document.domain.exceptions.indexing_errors import PermanentIndexingError
from app.document.domain.ports.file_downloader import FileDownloader
from app.document.infrastructure.download.http_file_downloader import (
    HttpFileDownloader,
)
from app.document.infrastructure.download.local_file_downloader import (
    LocalFileDownloader,
)


class ResourceFileDownloader(FileDownloader):
    def __init__(
        self,
        http_downloader: HttpFileDownloader,
        local_downloader: LocalFileDownloader,
        *,
        allow_local_uploads: bool,
    ) -> None:
        self._http_downloader = http_downloader
        self._local_downloader = local_downloader
        self._allow_local_uploads = allow_local_uploads

    async def download(self, source: str) -> bytes:
        if urlsplit(source).scheme == "local":
            if not self._allow_local_uploads:
                raise PermanentIndexingError("Local uploads are disabled")
            return await self._local_downloader.download(source)
        return await self._http_downloader.download(source)

    async def aclose(self) -> None:
        await self._http_downloader.aclose()

import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from app.document.domain.exceptions.indexing_errors import PermanentIndexingError
from app.document.infrastructure.download.local_file_downloader import (
    LocalFileDownloader,
)


class LocalFileDownloaderTests(unittest.IsolatedAsyncioTestCase):
    async def test_reads_uploaded_file_by_uuid(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            file_id = uuid4()
            (Path(directory) / str(file_id)).write_bytes(b"local document")

            content = await LocalFileDownloader(Path(directory)).download(
                f"local:///{file_id}"
            )

        self.assertEqual(content, b"local document")

    async def test_rejects_invalid_or_missing_upload_references(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            downloader = LocalFileDownloader(Path(directory))
            for source in (
                "local:///not-a-uuid",
                "local:///" + str(uuid4()) + "?path=../outside",
                f"local:///{uuid4()}",
            ):
                with self.subTest(source=source), self.assertRaises(
                    PermanentIndexingError
                ):
                    await downloader.download(source)

    async def test_rejects_files_over_size_limit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            file_id = uuid4()
            (Path(directory) / str(file_id)).write_bytes(b"12345")

            with self.assertRaises(PermanentIndexingError):
                await LocalFileDownloader(Path(directory), max_bytes=4).download(
                    f"local:///{file_id}"
                )

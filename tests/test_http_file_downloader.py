import unittest

import httpx

from app.document.domain.exceptions.indexing_errors import (
    InvalidSourceUrl,
    PermanentIndexingError,
)
from app.document.domain.services.source_url_policy import SourceUrlPolicy
from app.document.infrastructure.download.http_file_downloader import (
    HttpFileDownloader,
)

HOST = "example.supabase.co"
URL = f"https://{HOST}/storage/v1/object/sign/docs/a.pdf?token=secret-token"


async def public(_host: str) -> list[str]:
    return ["93.184.216.34"]


def downloader_with(handler, *, resolve=public, max_bytes: int = 1024) -> HttpFileDownloader:
    return HttpFileDownloader(
        SourceUrlPolicy(frozenset({HOST})),
        transport=httpx.MockTransport(handler),
        resolve=resolve,
        max_bytes=max_bytes,
    )


class HttpFileDownloaderTests(unittest.IsolatedAsyncioTestCase):
    async def test_downloads_the_file_without_credentials(self) -> None:
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(200, content=b"pdf bytes")

        downloader = downloader_with(handler)
        try:
            self.assertEqual(await downloader.download(URL), b"pdf bytes")
        finally:
            await downloader.aclose()

        self.assertEqual(str(requests[0].url), URL)
        self.assertNotIn("authorization", requests[0].headers)
        self.assertNotIn("apikey", requests[0].headers)

    async def test_refuses_unauthorized_links_before_any_request(self) -> None:
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(200, content=b"x")

        downloader = downloader_with(handler)
        try:
            with self.assertRaises(InvalidSourceUrl):
                await downloader.download("https://evil.example.com/storage/v1/object/a.pdf")
        finally:
            await downloader.aclose()
        self.assertEqual(requests, [])

    async def test_refuses_hosts_resolving_to_private_addresses(self) -> None:
        async def private(_host: str) -> list[str]:
            return ["93.184.216.34", "10.0.0.5"]

        downloader = downloader_with(lambda r: httpx.Response(200, content=b"x"), resolve=private)
        try:
            with self.assertRaises(InvalidSourceUrl):
                await downloader.download(URL)
        finally:
            await downloader.aclose()

    async def test_refused_statuses_are_permanent_and_never_leak_the_token(self) -> None:
        for status in (400, 401, 403, 404, 410):
            with self.subTest(status=status):
                downloader = downloader_with(lambda r, s=status: httpx.Response(s))
                try:
                    with self.assertRaises(PermanentIndexingError) as caught:
                        await downloader.download(URL)
                finally:
                    await downloader.aclose()
                self.assertNotIn("secret-token", str(caught.exception))
                self.assertIn(str(status), str(caught.exception))

    async def test_temporary_errors_are_retryable_and_never_leak_the_token(self) -> None:
        for status in (429, 500, 503):
            with self.subTest(status=status):
                downloader = downloader_with(lambda r, s=status: httpx.Response(s))
                try:
                    with self.assertRaises(RuntimeError) as caught:
                        await downloader.download(URL)
                finally:
                    await downloader.aclose()
                self.assertNotIsInstance(caught.exception, PermanentIndexingError)
                self.assertNotIn("secret-token", str(caught.exception))

    async def test_redirects_are_refused(self) -> None:
        downloader = downloader_with(
            lambda r: httpx.Response(302, headers={"Location": "https://internal.local/x"})
        )
        try:
            with self.assertRaises(PermanentIndexingError):
                await downloader.download(URL)
        finally:
            await downloader.aclose()

    async def test_too_large_files_are_refused(self) -> None:
        for response in (
            httpx.Response(200, content=b"x" * 2000),  # taille réelle
            httpx.Response(200, content=b"x", headers={"Content-Length": "5000"}),  # annoncée
        ):
            with self.subTest(headers=dict(response.headers)):
                downloader = downloader_with(lambda r, resp=response: resp, max_bytes=1000)
                try:
                    with self.assertRaises(PermanentIndexingError):
                        await downloader.download(URL)
                finally:
                    await downloader.aclose()


if __name__ == "__main__":
    unittest.main()

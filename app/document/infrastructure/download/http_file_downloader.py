import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

import httpx

from app.document.domain.exceptions.indexing_errors import (
    InvalidSourceUrl,
    PermanentIndexingError,
)
from app.document.domain.ports.file_downloader import FileDownloader
from app.document.domain.services.source_url_policy import SourceUrlPolicy

MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024
# Lien expiré, privé ou introuvable : le renvoyer à l'identique ne servirait à rien.
REFUSED_STATUSES = {400, 401, 403, 404, 410}


async def resolve_addresses(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(
        host, 443, type=socket.SOCK_STREAM
    )
    return [str(info[4][0]) for info in infos]


class HttpFileDownloader(FileDownloader):
    """Télécharge un fichier depuis un lien (URL signée ou publique Supabase Storage).

    Aucun identifiant n'est envoyé : le lien suffit. Les messages d'erreur ne
    contiennent jamais l'URL, qui peut porter un jeton.
    """

    def __init__(
        self,
        policy: SourceUrlPolicy,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        resolve: Callable[[str], Awaitable[list[str]]] = resolve_addresses,
        max_bytes: int = MAX_DOWNLOAD_BYTES,
    ) -> None:
        self._policy = policy
        self._resolve = resolve
        self._max_bytes = max_bytes
        self._client = httpx.AsyncClient(
            follow_redirects=False,  # une redirection pourrait sortir de l'hôte autorisé
            timeout=httpx.Timeout(60.0, connect=10.0),
            transport=transport,
        )

    async def download(self, url: str) -> bytes:
        self._policy.validate(url)  # revérifié : la ligne en base a pu être modifiée
        await self._ensure_public_host(urlsplit(url).hostname or "")

        async with self._client.stream("GET", url) as response:
            if response.is_redirect:
                raise PermanentIndexingError("The source link redirects, which is refused")
            if response.status_code in REFUSED_STATUSES:
                raise PermanentIndexingError(
                    f"The source link was refused (HTTP {response.status_code}): "
                    "it may be expired, private or deleted"
                )
            if response.status_code >= 400:  # 429, 5xx... : temporaire
                raise RuntimeError(f"Download failed with HTTP {response.status_code}")
            declared = response.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > self._max_bytes:
                raise PermanentIndexingError(_too_large(self._max_bytes))
            chunks: list[bytes] = []
            total = 0
            async for chunk in response.aiter_bytes():
                total += len(chunk)
                if total > self._max_bytes:
                    raise PermanentIndexingError(_too_large(self._max_bytes))
                chunks.append(chunk)
        return b"".join(chunks)

    async def _ensure_public_host(self, host: str) -> None:
        """Défense en plus de la liste d'hôtes : refuse un nom qui pointe vers le réseau interne."""
        for address in await self._resolve(host):
            if not ipaddress.ip_address(address).is_global:
                raise InvalidSourceUrl("The source host resolves to a non-public address")

    async def aclose(self) -> None:
        await self._client.aclose()


def _too_large(limit: int) -> str:
    return f"The file is larger than {limit // (1024 * 1024)} MB"

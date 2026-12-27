from dataclasses import dataclass
from urllib.parse import urlsplit
from uuid import UUID

from app.document.domain.exceptions.indexing_errors import InvalidSourceUrl

STORAGE_PATH_PREFIX = "/storage/v1/object/"  # chemin des objets Supabase Storage


@dataclass(frozen=True, slots=True)
class SourceUrlPolicy:
    """Seuls les liens HTTPS vers un hôte autorisé sont téléchargés.

    Sans cette règle, quiconque connaît le jeton interne pourrait faire appeler
    n'importe quelle adresse (réseau interne, métadonnées cloud) par ce service.
    Une liste d'hôtes vide refuse tout.
    """

    allowed_hosts: frozenset[str]
    path_prefix: str = STORAGE_PATH_PREFIX
    allow_local_uploads: bool = False

    def validate(self, url: str) -> None:
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError as error:
            raise InvalidSourceUrl("Source URL is malformed") from error
        if parts.scheme == "local":
            try:
                UUID(parts.path.removeprefix("/"))
            except ValueError as error:
                raise InvalidSourceUrl("Local upload URL is malformed") from error
            if (
                not self.allow_local_uploads
                or parts.netloc
                or parts.path.count("/") != 1
                or parts.query
                or parts.fragment
            ):
                raise InvalidSourceUrl("Local uploads are disabled")
            return

        host = (parts.hostname or "").lower()
        if (
            parts.scheme != "https"
            or parts.username is not None
            or parts.password is not None
            or port not in (None, 443)
            or host not in {allowed.lower() for allowed in self.allowed_hosts}
            or not parts.path.startswith(self.path_prefix)
            or ".." in parts.path.split("/")
        ):
            raise InvalidSourceUrl(
                "Source URL must be an https link to an allowed storage host"
            )

import secrets
from ipaddress import ip_address
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.shared.infrastructure.settings import Settings, get_settings

bearer_scheme = HTTPBearer(auto_error=False)


async def authenticate_internal_service(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(bearer_scheme)
    ],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """Authentifie NestJS ou, si activé, la page de test sur la boucle locale."""
    client_host = request.client.host if request.client is not None else ""
    try:
        is_loopback_client = ip_address(client_host).is_loopback
    except ValueError:
        is_loopback_client = False

    if (
        settings.allow_local_test_auth
        and is_loopback_client
        and request.url.hostname in {"localhost", "127.0.0.1", "::1"}
        and credentials is None
    ):
        return

    expected_token = settings.internal_api_token.get_secret_value()
    if credentials is None or not secrets.compare_digest(
        credentials.credentials.encode(), expected_token.encode()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )

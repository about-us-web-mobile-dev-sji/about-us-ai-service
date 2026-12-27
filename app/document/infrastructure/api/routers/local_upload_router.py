import asyncio
import ipaddress
import mimetypes
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile

from app.document.application.use_cases.commands.register_indexing_request.register_indexing_request import (
    RegisterIndexingRequest,
)
from app.document.application.use_cases.commands.register_indexing_request.register_indexing_request_input import (
    RegisterIndexingRequestInput,
)
from app.document.domain.exceptions.indexing_request_conflict import (
    IndexingRequestConflict,
)
from app.document.infrastructure.api.dependencies import (
    get_register_indexing_request,
)
from app.document.infrastructure.api.dto.responses.resource_receipt import (
    ResourceReceipt,
)
from app.shared.infrastructure.security import authenticate_internal_service
from app.shared.infrastructure.settings import Settings, get_settings

MAX_LOCAL_UPLOAD_BYTES = 50 * 1024 * 1024
SUPPORTED_MIME_TYPES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/webp",
}

router = APIRouter()


def _is_loopback_request(request: Request) -> bool:
    client_host = request.client.host if request.client is not None else ""
    try:
        is_loopback_client = ipaddress.ip_address(client_host).is_loopback
    except ValueError:
        return False
    return is_loopback_client and request.url.hostname in {
        "localhost",
        "127.0.0.1",
        "::1",
    }


@router.post(
    "/internal/resources/local",
    status_code=202,
    response_model=ResourceReceipt,
    dependencies=[Depends(authenticate_internal_service)],
)
async def upload_local_resource(
    request: Request,
    resource_id: Annotated[UUID, Form(alias="resourceId")],
    espace_id: Annotated[UUID, Form(alias="espaceId")],
    file: Annotated[UploadFile, File()],
    use_case: Annotated[
        RegisterIndexingRequest, Depends(get_register_indexing_request)
    ],
    settings: Annotated[Settings, Depends(get_settings)],
    version: Annotated[int, Form(ge=1)] = 1,
    mime_type: Annotated[str | None, Form(alias="mimeType")] = None,
) -> ResourceReceipt:
    if not settings.allow_local_test_auth or not _is_loopback_request(request):
        raise HTTPException(status_code=404, detail="Not found")

    content = await file.read(MAX_LOCAL_UPLOAD_BYTES + 1)
    await file.close()
    if len(content) > MAX_LOCAL_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File is larger than 50 MB")
    if not content:
        raise HTTPException(status_code=422, detail="File is empty")

    detected_mime_type = (
        mime_type
        or file.content_type
        or mimetypes.guess_type(file.filename or "")[0]
        or ""
    ).split(";", maxsplit=1)[0].strip().lower()
    if detected_mime_type == "application/octet-stream":
        detected_mime_type = mimetypes.guess_type(file.filename or "")[0] or ""
    if detected_mime_type not in SUPPORTED_MIME_TYPES:
        raise HTTPException(
            status_code=415,
            detail="Supported files: PDF, PNG, JPEG, and WebP",
        )

    upload_id = uuid4()
    storage_root = settings.local_test_upload_dir.expanduser().resolve()
    stored_path = storage_root / str(upload_id)
    keep_file = False
    try:
        await asyncio.to_thread(storage_root.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(stored_path.write_bytes, content)

        result = await use_case.execute(
            RegisterIndexingRequestInput(
                resource_id=resource_id,
                espace_id=espace_id,
                source_url=f"local:///{upload_id}",
                document_version=version,
                mime_type=detected_mime_type,
                nom=file.filename,
            )
        )
        keep_file = result.status == "accepted"
    except IndexingRequestConflict as error:
        raise HTTPException(
            status_code=409,
            detail="This resource version was already received for another espace",
        ) from error
    finally:
        await file.close()
        if not keep_file:
            await asyncio.to_thread(stored_path.unlink, missing_ok=True)

    return ResourceReceipt(
        resource_id=resource_id,
        version=version,
        status=result.status,
    )

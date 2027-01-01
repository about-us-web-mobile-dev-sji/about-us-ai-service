from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.document.application.use_cases.commands.delete_resource.delete_resource import (
    DeleteResource,
)
from app.document.application.use_cases.commands.register_indexing_request.register_indexing_request import (
    RegisterIndexingRequest,
)
from app.document.domain.exceptions.indexing_errors import InvalidSourceUrl
from app.document.domain.exceptions.indexing_request_conflict import (
    IndexingRequestConflict,
)
from app.document.infrastructure.api.dependencies import (
    get_delete_resource,
    get_register_indexing_request,
)
from app.document.infrastructure.api.dto.resource_index_request import (
    ResourceIndexRequest,
)
from app.document.infrastructure.api.dto.responses.resource_receipt import (
    ResourceReceipt,
)
from app.shared.infrastructure.security import authenticate_internal_service

router = APIRouter()


@router.post(
    "/internal/resources",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ResourceReceipt,
    responses={
        401: {"description": "Jeton interne absent ou invalide"},
        409: {"description": "Même ressource et version, mais un autre espace"},
        422: {"description": "Corps invalide ou lien non autorisé"},
    },
)
async def register_resource(
    request: ResourceIndexRequest,
    _: Annotated[None, Depends(authenticate_internal_service)],
    use_case: Annotated[
        RegisterIndexingRequest, Depends(get_register_indexing_request)
    ],
) -> ResourceReceipt:
    """Enregistre le document à indexer ; le service le télécharge ensuite en arrière-plan."""
    try:
        output = await use_case.execute(request.to_input())
    except InvalidSourceUrl as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)
        ) from error
    except IndexingRequestConflict as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This resource version was already received for another espace",
        ) from error
    return ResourceReceipt(
        resource_id=request.resource_id, version=request.version, status=output.status
    )


@router.delete(
    "/internal/resources/{resource_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={401: {"description": "Jeton interne absent ou invalide"}},
)
async def delete_resource(
    resource_id: UUID,
    _: Annotated[None, Depends(authenticate_internal_service)],
    use_case: Annotated[DeleteResource, Depends(get_delete_resource)],
) -> Response:
    """Retire la ressource de l'index ; ses passages ne sont plus récupérés. Idempotent."""
    await use_case.execute(resource_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

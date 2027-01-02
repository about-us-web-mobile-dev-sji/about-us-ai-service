import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.chat.application.use_cases.commands.send_message.send_message import (
    SendMessage,
)
from app.chat.infrastructure.api.dependencies import get_send_message
from app.chat.infrastructure.api.dto.request.chat_request import ChatRequest
from app.chat.infrastructure.api.dto.response.chat_message_response import (
    ChatMessageResponse,
)
from app.chat.infrastructure.api.dto.response.chat_reference_response import (
    ChatReferenceResponse,
)
from app.chat.infrastructure.api.dto.response.chat_response import (
    ChatResponse,
)
from app.chat.infrastructure.llm.chat_model_error import ChatModelError
from app.shared.infrastructure.security import authenticate_internal_service

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post(
    "/chat",
    response_model=ChatResponse,
    response_model_exclude_none=True,
    responses={
        401: {"description": "Jeton interne absent ou invalide"},
        422: {"description": "Périmètre allowedEspaceIds absent ou invalide"},
        502: {"description": "Le fournisseur du modèle n'a pas répondu correctement"},
        503: {"description": "Le chat n'est pas configuré"},
    },
)
async def chat(
    request: ChatRequest,
    _: Annotated[None, Depends(authenticate_internal_service)],
    use_case: Annotated[SendMessage, Depends(get_send_message)],
) -> ChatResponse:
    try:
        messages = request.to_entities()
        message = await use_case.execute(
            messages,
            allowed_espace_ids=tuple(request.allowed_espace_ids or ()),
            espace_id=request.espace_id,
            resource_ids=request.resource_ids,
            no_context=request.no_context,
        )
    except ChatModelError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The chat model could not generate a response",
        ) from error
    title = None
    if request.generate_title:
        try:
            title = await use_case.generate_title(messages)
        except ChatModelError:
            logger.exception("Could not generate the optional conversation title")
    return ChatResponse(
        message=ChatMessageResponse(role=message.role, content=message.content),
        references=(
            [
                ChatReferenceResponse.from_entity(reference)
                for reference in message.references
            ]
            if message.references
            else None
        ),
        title=title,
        model=message.model,
    )

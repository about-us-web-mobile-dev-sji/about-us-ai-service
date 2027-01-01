from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.document.application.use_cases.commands.register_indexing_request.register_indexing_request import (
    RegisterIndexingRequest,
)
from app.document.application.use_cases.commands.delete_resource.delete_resource import (
    DeleteResource,
)
from app.document.application.use_cases.queries.get_indexing_statuses.get_indexing_statuses import (
    GetIndexingStatuses,
)
from app.document.domain.services.source_url_policy import SourceUrlPolicy
from app.document.infrastructure.persistence.orm.sqlalchemy_indexing_status_reader import (
    SqlAlchemyIndexingStatusReader,
)
from app.document.infrastructure.persistence.orm.sqlalchemy_resource_removal import (
    SqlAlchemyResourceRemoval,
)
from app.document.infrastructure.persistence.orm.sqlalchemy_indexing_request_repository import (
    SqlAlchemyIndexingRequestRepository,
)
from app.document.infrastructure.persistence.orm.sqlalchemy_unit_of_work import (
    SqlAlchemyUnitOfWork,
)
from app.shared.infrastructure.database import get_session
from app.shared.infrastructure.settings import Settings, get_settings


def get_register_indexing_request(
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RegisterIndexingRequest:
    return RegisterIndexingRequest(
        SqlAlchemyIndexingRequestRepository(session),
        SqlAlchemyUnitOfWork(session),
        SourceUrlPolicy(
            settings.allowed_source_hosts,
            allow_local_uploads=settings.allow_local_test_auth,
        ),
    )


def get_delete_resource(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> DeleteResource:
    return DeleteResource(
        SqlAlchemyResourceRemoval(session), SqlAlchemyUnitOfWork(session)
    )


def get_indexing_statuses(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> GetIndexingStatuses:
    return GetIndexingStatuses(SqlAlchemyIndexingStatusReader(session))

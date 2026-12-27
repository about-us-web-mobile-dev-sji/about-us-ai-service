from app.document.application.use_cases.commands.register_indexing_request.register_indexing_request_input import (
    RegisterIndexingRequestInput,
)
from app.document.application.use_cases.commands.register_indexing_request.register_indexing_request_output import (
    RegisterIndexingRequestOutput,
)
from app.document.domain.entities.indexing_request import IndexingRequest
from app.document.domain.enums.indexing_request_registration import (
    IndexingRequestRegistration,
)
from app.document.domain.exceptions.indexing_request_conflict import (
    IndexingRequestConflict,
)
from app.document.domain.repositories.indexing_request_repository import (
    IndexingRequestRepository,
)
from app.document.domain.repositories.unit_of_work import UnitOfWork
from app.document.domain.services.source_url_policy import SourceUrlPolicy


class RegisterIndexingRequest:
    def __init__(
        self,
        repository: IndexingRequestRepository,
        unit_of_work: UnitOfWork,
        source_url_policy: SourceUrlPolicy,
    ) -> None:
        self._repository = repository
        self._unit_of_work = unit_of_work
        self._source_url_policy = source_url_policy

    async def execute(
        self, data: RegisterIndexingRequestInput
    ) -> RegisterIndexingRequestOutput:
        self._source_url_policy.validate(data.source_url)  
        request = IndexingRequest.create(
            data.resource_id,
            data.espace_id,
            data.source_url,
            data.document_version,
            data.mime_type,
            data.nom,
        )
        registration = await self._repository.register(request)
        if registration is IndexingRequestRegistration.CONFLICT:
            raise IndexingRequestConflict(
                f"Resource {request.resource_id} version {request.document_version} "
                "was already received for another espace"
            )
        await self._unit_of_work.commit()
        status = (
            "accepted"
            if registration is IndexingRequestRegistration.CREATED
            else "duplicate"
        )
        return RegisterIndexingRequestOutput(status=status)

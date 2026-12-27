from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.document.domain.entities.indexing_request import IndexingRequest
from app.document.domain.enums.indexing_request_registration import (
    IndexingRequestRegistration,
)
from app.document.domain.repositories.indexing_request_repository import (
    IndexingRequestRepository,
)
from app.document.infrastructure.persistence.mappers.indexing_request_mapper import (
    IndexingRequestMapper,
)
from app.document.infrastructure.persistence.orm.resource_event_inbox import (
    ResourceEventInbox,
)


# La table garde son ancien nom (resource_event_inbox) pour éviter une migration.
EVENT_TYPE = "indexing.requested"


class SqlAlchemyIndexingRequestRepository(IndexingRequestRepository):
    MAX_ATTEMPTS = 5
    PROCESSING_LEASE = timedelta(minutes=30)

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def register(
        self, request: IndexingRequest
    ) -> IndexingRequestRegistration:
        payload = IndexingRequestMapper.to_payload(request)
        statement = (
            insert(ResourceEventInbox)
            .values(
                event_id=request.id,
                event_type=EVENT_TYPE,
                event_version=1,
                payload=payload,
            )
            .on_conflict_do_nothing(index_elements=[ResourceEventInbox.event_id])
            .returning(ResourceEventInbox.event_id)
        )
        result = await self._session.execute(statement)
        if result.scalar_one_or_none() is not None:
            return IndexingRequestRegistration.CREATED

        existing = await self._session.scalar(
            select(ResourceEventInbox).where(ResourceEventInbox.event_id == request.id)
        )
        if existing is None:
            raise RuntimeError(
                f"Indexing request {request.id} conflicted but could not be read"
            )
        # Le lien change à chaque envoi (jeton) : seul l'espace compte. Il détermine
        # les droits d'accès aux passages, il ne doit pas rester périmé en silence.
        if existing.payload.get("espace_id") != str(request.espace_id):
            return IndexingRequestRegistration.CONFLICT
        return IndexingRequestRegistration.DUPLICATE

    async def claim_next_pending(self) -> IndexingRequest | None:
        expired_lease = and_(
            ResourceEventInbox.processing_status == "processing",
            ResourceEventInbox.processing_started_at.is_not(None),
            ResourceEventInbox.processing_started_at
            < func.now() - self.PROCESSING_LEASE,
        )
        available = and_(
            ResourceEventInbox.processing_status == "pending",
            ResourceEventInbox.available_at <= func.now(),
        )
        row = await self._session.scalar(
            select(ResourceEventInbox)
            .where(or_(available, expired_lease))
            .order_by(ResourceEventInbox.received_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if row is None:
            return None

        if row.attempt_count >= self.MAX_ATTEMPTS:
            row.processing_status = "failed"
            row.processing_started_at = None
            row.last_error = row.last_error or "Processing lease expired"
            return None

        row.processing_status = "processing"
        row.processing_started_at = datetime.now(timezone.utc)
        row.attempt_count += 1
        try:
            return IndexingRequestMapper.from_payload(row.payload)
        except (KeyError, TypeError, ValueError) as error:
            row.processing_status = "failed"
            row.processing_started_at = None
            row.last_error = f"Invalid inbox payload: {error}"[:4000]
            return None

    async def mark_processed(self, request_id: UUID) -> None:
        row = await self._session.get(ResourceEventInbox, request_id)
        if row is None or row.processing_status != "processing":
            raise RuntimeError(f"Indexing request {request_id} is not being processed")
        row.processing_status = "processed"
        row.processing_started_at = None
        row.last_error = None

    async def mark_failed(
        self, request_id: UUID, error: str, *, retry: bool = True
    ) -> None:
        row = await self._session.get(ResourceEventInbox, request_id)
        if row is None or row.processing_status != "processing":
            raise RuntimeError(f"Indexing request {request_id} is not being processed")

        row.last_error = error[:4000]
        row.processing_started_at = None
        if not retry or row.attempt_count >= self.MAX_ATTEMPTS:
            row.processing_status = "failed"
            return

        retry_seconds = min(30 * (2 ** (row.attempt_count - 1)), 3600)
        row.processing_status = "pending"
        row.available_at = datetime.now(timezone.utc) + timedelta(
            seconds=retry_seconds
        )

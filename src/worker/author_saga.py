import logging
from typing import Awaitable, Callable, NoReturn

from sqlalchemy.ext.asyncio import async_sessionmaker
from temporalio.exceptions import ApplicationError

from src.client.bio_author_client import BiographyServiceClient
from src.core.db import async_session_maker
from src.core.enums import SagaStatus
from src.models.saga_request import SagaRequest
from src.repositories.saga_request import SagaRequestRepository
from src.schemas.author import (
    CreateAuthorSagaInput,
    CreateAuthorSagaResult,
    CompensationSummary,
    CompensationResult,
)
from src.worker.author import SAGA_KIND, create_author_step, delete_author_step
from src.worker.biography import create_biography_step, delete_biography_step

logger = logging.getLogger(__name__)


class CreateAuthorSaga:
    def __init__(self, bio_client: BiographyServiceClient, session_factory: async_sessionmaker = async_session_maker):
        self.bio_client = bio_client
        self.session_factory = session_factory


    @staticmethod
    async def _compensate(step: Callable[..., Awaitable[None]], *args) -> CompensationResult:
        try:
            await step(*args)
            return CompensationResult(attempted=True, success=True)
        except Exception as exc:
            logger.exception("Компенсация %s не удалась", step.__name__)
            return CompensationResult(attempted=True, success=False, details=str(exc))

    async def _start(self, request_id: str) -> SagaRequest:
        async with self.session_factory() as session:
            saga = await SagaRequestRepository(session).start(SAGA_KIND, request_id)
            await session.commit()
            return saga

    async def _finish(self, request_id: str, status: SagaStatus, error: str | None = None) -> None:
        async with self.session_factory() as session:
            await SagaRequestRepository(session).finish(SAGA_KIND, request_id, status, error)
            await session.commit()
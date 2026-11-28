import asyncio
import logging

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker
from temporalio import activity
from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.exceptions import ApplicationError
from temporalio.worker import Worker

from src.client.bio_author_client import BiographyServiceClient
from src.core.config import settings
from src.core.db import async_session_maker
from src.core.enums import SagaStatus
from src.exception.biography_exception import BiographyBadResponseError
from src.repositories.saga_request import SagaRequestRepository
from src.schemas.author import CreateAuthorSagaInput
from src.worker.author import SAGA_KIND, create_author_step, delete_author_step
from src.worker.biography import create_biography_step, delete_biography_step
from src.worker.workflows import CreateAuthorWorkflow


class SagaActivities:
    def __init__(self, bio_client: BiographyServiceClient, session_factory: async_sessionmaker):
        self.bio_client = bio_client
        self.session_factory = session_factory

    async def _start_saga(self, request_id: str):
        async with self.session_factory() as session:
            saga = await SagaRequestRepository(session).start(SAGA_KIND, request_id)
            await session.commit()
            return saga

    async def _finish_saga(self, request_id: str, status: SagaStatus, error: str | None = None) -> None:
        async with self.session_factory() as session:
            await SagaRequestRepository(session).finish(SAGA_KIND, request_id, status, error)
            await session.commit()

    @activity.defn(name="create_author")
    async def create_author(self, inp: CreateAuthorSagaInput) -> str:
        saga = await self._start_saga(inp.request_id)
        if saga.status == SagaStatus.COMPLETED and saga.result_id is not None:
            return str(saga.result_id)
        if saga.status in (SagaStatus.FAILED, SagaStatus.COMPENSATED):
            raise ApplicationError(
                f"Сага {inp.request_id} уже завершилась ошибкой",
                type="SagaAlreadyFailed",
                non_retryable=True,
            )

        author_id = await create_author_step(self.session_factory, inp)
        if not inp.has_biography:
            await self._finish_saga(inp.request_id, SagaStatus.COMPLETED)
        return author_id

    @activity.defn(name="create_biography")
    async def create_biography(self, author_id: str, inp: CreateAuthorSagaInput) -> None:
        async with self.session_factory() as session:
            saga = await SagaRequestRepository(session).get(SAGA_KIND, inp.request_id)
        if saga is not None and saga.status == SagaStatus.COMPLETED:
            return

        try:
            await create_biography_step(self.bio_client, author_id, inp)
        except BiographyBadResponseError as exc:
            raise ApplicationError(
                str(exc),
                type="BiographyBadResponseError",
                non_retryable=True,
            ) from exc
        await self._finish_saga(inp.request_id, SagaStatus.COMPLETED)

    @activity.defn(name="delete_biography")
    async def delete_biography(self, author_id: str) -> None:
        await delete_biography_step(self.bio_client, author_id)

    @activity.defn(name="delete_author")
    async def delete_author(self, author_id: str, request_id: str) -> None:
        await delete_author_step(self.session_factory, author_id)
        await self._finish_saga(request_id, SagaStatus.COMPENSATED)


async def run_worker() -> None:
    client = await Client.connect(
        settings.temporal_host,
        namespace=settings.temporal_namespace,
        data_converter=pydantic_data_converter,
    )
    async with httpx.AsyncClient(
        base_url=settings.biography_service_url, timeout=settings.timeout
    ) as http:
        activities = SagaActivities(BiographyServiceClient(http), async_session_maker)
        worker = Worker(
            client,
            task_queue=settings.temporal_task_queue,
            workflows=[CreateAuthorWorkflow],
            activities=[
                activities.create_author,
                activities.create_biography,
                activities.delete_biography,
                activities.delete_author,
            ],
        )
        await worker.run()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()

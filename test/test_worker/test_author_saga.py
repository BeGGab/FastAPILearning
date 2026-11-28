import uuid
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select
from temporalio.exceptions import ApplicationError

from src.core.enums import SagaStatus
from src.exception.biography_exception import (
    BiographyBadResponseError,
    BiographyNotFoundError,
    BiographyServiceUnavailableError,
)
from src.models.author import Author
from src.repositories.author import AuthorRepository
from src.repositories.saga_request import SagaRequestRepository
from src.schemas.author import CreateAuthorSagaInput
from src.worker.author import SAGA_KIND
from src.worker.worker import SagaActivities


def make_input(*, with_biography: bool = True) -> CreateAuthorSagaInput:
    return CreateAuthorSagaInput(
        request_id=str(uuid.uuid4()),
        name=f"Author {uuid.uuid4().hex[:8]}",
        books=[],
        biography_text="Русский писатель" if with_biography else None,
        year_of_birth=1828 if with_biography else None,
        year_of_death=1910 if with_biography else None,
    )


def activities(async_session_factory, bio_client=None) -> tuple[SagaActivities, AsyncMock]:
    client = bio_client or AsyncMock()
    return SagaActivities(client, async_session_factory), client


async def author_count(async_session_factory, name: str) -> int:
    async with async_session_factory() as session:
        return await session.scalar(select(func.count()).select_from(Author).where(Author.name == name))


@pytest.mark.asyncio
async def test_create_author_twice_creates_one_author(async_session_factory):
    saga, bio_client = activities(async_session_factory)
    inp = make_input()

    first = await saga.create_author(inp)
    second = await saga.create_author(inp)

    assert first == second
    assert await author_count(async_session_factory, inp.name) == 1
    bio_client.create_biography_for_author.assert_not_called()

    await saga.create_biography(first, inp)
    await saga.create_biography(first, inp)
    bio_client.create_biography_for_author.assert_awaited_once()


@pytest.mark.asyncio
async def test_unavailable_biography_does_not_compensate(async_session_factory):
    saga, bio_client = activities(async_session_factory)
    bio_client.create_biography_for_author.side_effect = BiographyServiceUnavailableError("biography", "503")
    inp = make_input()

    author_id = await saga.create_author(inp)

    with pytest.raises(BiographyServiceUnavailableError):
        await saga.create_biography(author_id, inp)

    bio_client.delete_biography.assert_not_called()
    async with async_session_factory() as session:
        row = await SagaRequestRepository(session).get(SAGA_KIND, inp.request_id)
        assert row.status == SagaStatus.PROCESSING
        assert await AuthorRepository(session).get_id(id=row.result_id) is not None


@pytest.mark.asyncio
async def test_permanent_biography_error_is_non_retryable(async_session_factory):
    saga, bio_client = activities(async_session_factory)
    bio_client.create_biography_for_author.side_effect = BiographyBadResponseError("biography", "400")
    inp = make_input()

    author_id = await saga.create_author(inp)

    with pytest.raises(ApplicationError) as error:
        await saga.create_biography(author_id, inp)

    assert error.value.non_retryable
    assert error.value.type == "BiographyBadResponseError"
    bio_client.delete_biography.assert_not_called()
    async with async_session_factory() as session:
        assert await AuthorRepository(session).get_id(id=uuid.UUID(author_id)) is not None


@pytest.mark.asyncio
async def test_compensation_removes_author_and_missing_biography_is_success(async_session_factory):
    saga, bio_client = activities(async_session_factory)
    inp = make_input()
    author_id = await saga.create_author(inp)
    bio_client.delete_biography.side_effect = BiographyNotFoundError("biography", str(author_id))

    await saga.delete_biography(author_id)
    await saga.delete_biography(author_id)
    await saga.delete_author(author_id, inp.request_id)
    await saga.delete_author(author_id, inp.request_id)

    async with async_session_factory() as session:
        row = await SagaRequestRepository(session).get(SAGA_KIND, inp.request_id)
        assert row.status == SagaStatus.COMPENSATED
        assert await AuthorRepository(session).get_id(id=uuid.UUID(author_id)) is None

import asyncio
import os
from pathlib import Path

import pytest
import pytest_asyncio
import redis.asyncio as redis
from alembic import command
from alembic.config import Config
from httpx import AsyncClient, ASGITransport
from testcontainers.postgres import PostgresContainer
from testcontainers.redis import RedisContainer
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from unittest.mock import AsyncMock

from src.application import get_app
from src.core.redis import RedisClient
from src.repositories.author import AuthorRepository
from src.core.dependencies import get_author_service
from src.service.author import AuthorService
from src.exception.biography_exception import BiographyNotFoundError

os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")

ROOT_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session", autouse=True)
def redis_container():
    with RedisContainer("redis:7-alpine") as redis:
        yield redis


@pytest_asyncio.fixture
async def redis_client(redis_container):
    host = redis_container.get_container_host_ip()
    port = redis_container.get_exposed_port(6379)
    client = redis.from_url(
        f"redis://{host}:{port}/0",
        encoding="utf-8",
        decode_responses=True,
    )

    yield client 

    await client.flushdb()
    await client.aclose()


@pytest_asyncio.fixture
async def cache_service(redis_client) -> RedisClient:
    return RedisClient(redis_client)



@pytest.fixture(scope="session", autouse=True)
def postgres_container():
    with PostgresContainer("postgres:15-alpine") as postgres:
        yield postgres


@pytest_asyncio.fixture(scope="session")
async def async_engine(postgres_container):
    database_url = postgres_container.get_connection_url()
    database_url = (
        database_url
        .replace("postgresql+psycopg2://", "postgresql+asyncpg://")
        .replace("postgresql://", "postgresql+asyncpg://")
        .replace("postgres://", "postgresql+asyncpg://")
    )
    engine = create_async_engine(database_url, echo=False)
    yield engine
    await engine.dispose()

@pytest_asyncio.fixture(scope="session")
async def async_session_factory(async_engine):
    return async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)

@pytest_asyncio.fixture(scope="session", autouse=True)
async def setup_database(async_engine):
    alembic_cfg = Config(str(ROOT_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("sqlalchemy.url", async_engine.url.render_as_string(hide_password=False))
    await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
    yield


@pytest_asyncio.fixture
async def db_session(async_session_factory, setup_database):
    async with async_session_factory() as session:
        try:
            yield session
        finally:
            await session.rollback()


@pytest_asyncio.fixture
async def author_repository(db_session):
    return AuthorRepository(db_session)


@pytest.fixture
def mock_author_client():
    client = AsyncMock()
    client.get_biography = AsyncMock(side_effect=BiographyNotFoundError("biography", "test"))
    return client


@pytest.fixture
def mock_saga_starter():
    return AsyncMock()


@pytest_asyncio.fixture
async def author_service(db_session, author_repository, cache_service, mock_author_client, mock_saga_starter):
    return AuthorService(
        session=db_session,
        repository=author_repository,
        cache=cache_service,
        author_client=mock_author_client,
        saga_starter=mock_saga_starter,
    )


@pytest.fixture
def app():
    return get_app()


@pytest_asyncio.fixture
async def async_client(app, author_service, cache_service):
    app.dependency_overrides[get_author_service] = lambda: author_service
    app.state.cache = cache_service

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

    app.dependency_overrides.clear()
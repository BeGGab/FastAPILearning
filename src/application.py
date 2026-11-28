import logging
from starlette.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi import FastAPI
from contextlib import asynccontextmanager

import redis.asyncio as redis
from src.core.redis import RedisClient


from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter

from src.core.config_logging import setup_logging
from src.exception.exception_handlers import setup_exception_handlers
from src.routers.v1.user import router as user_router
from src.routers.v1.author import router as author_router
from src.routers.v1.student import router as student_router
from src.routers.v1.courses import router as courses_router
from src.core.config import settings


setup_logging()

logger = logging.getLogger(__name__)

redis_client = redis.from_url(settings.redis_url)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.temporal_client = await Client.connect(
        settings.temporal_host,
        namespace=settings.temporal_namespace,
        data_converter=pydantic_data_converter
    )
    app.state.cache = RedisClient(
        redis_client, 
        default_ttl=settings.ttl
    )
    yield
    await redis_client.aclose()


def get_app() -> FastAPI:
    """
    Get FastAPI application.

    This is the main constructor of an application.

    :return: application.
    """
    app = FastAPI(
        lifespan=lifespan,
        docs_url="/docs",
        openapi_url="/openapi.json",
        default_response_class=JSONResponse,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[],  # Указывайте здесь домены вашего фронтенда
        allow_credentials=True,
        allow_origin_regex=r"http://localhost:.*",  # Для локальной разработки
        allow_methods=["*"],
        allow_headers=["*"],
    )
    logger.info("Запуск приложения")
    app.include_router(user_router)
    app.include_router(author_router)
    app.include_router(student_router)
    app.include_router(courses_router)
    setup_exception_handlers(app)

    return app

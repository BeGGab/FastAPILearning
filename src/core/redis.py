import ujson
import logging

from typing import Optional, Any


from redis.exceptions import RedisError

from src.core.config import settings

logger = logging.getLogger(__name__)


class RedisClient:
    def __init__(self, connection, default_ttl: int | None = None):
        self.redis = connection
        self.default_ttl = settings.ttl if default_ttl is None else default_ttl


    async def get(self, key: str) -> Optional[Any]:
        cached = await self.redis.get(key)
        if cached is None:
            return None
        return ujson.loads(cached)

    
    async def set(self, key: str, value: Any, ttl: int = None) -> None:
        ttl = ttl if ttl is not None else self.default_ttl
        try:
            await self.redis.setex(key, ttl, ujson.dumps(value, default=str))
        except RedisError:
            logger.warning("cahce set ошибка key: %s", key, exc_info=True)
    
    async def update(self, key: Any, value: Any, ttl: int = None) -> None:
        try:
            await self.set(key, value, ttl)
        except RedisError:
            logger.warning("cahce update ошибка key: %s", key, exc_info=True)

    
    async def delete(self, key: str) -> None:
        try:
            await self.redis.delete(key)
        except RedisError:
            logger.warning("cahce delete ошибка key: %s", key, exc_info=True)




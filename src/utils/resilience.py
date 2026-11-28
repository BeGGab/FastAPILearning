import httpx

from redress import (
    CircuitBreaker,
    Classification,
    ErrorClass,
    AsyncPolicy,
    AsyncRetry
)
from redress.strategies import decorrelated_jitter

from src.exception.client_exception import BadRequestError, NotFoundError, ConflictError, ValidationError
from src.exception.server_exception import ServiceUnavailableError, InternalServerError
from src.exception.biography_exception import BiographyServiceUnavailableError
from src.core.config import settings



RETRYABLE_ERRORS = (
    BiographyServiceUnavailableError,
    ServiceUnavailableError,
    InternalServerError,
    httpx.TimeoutException,
    httpx.NetworkError
)

def classify_error(exc: BaseException) -> ErrorClass:
    if isinstance(exc, RETRYABLE_ERRORS):
        return ErrorClass.TRANSIENT
    return ErrorClass.PERMANENT

        
policy = AsyncPolicy(
    retry=AsyncRetry(  
        classifier=classify_error,
        strategy=decorrelated_jitter(max_s=5.0),
        max_attempts=settings.max_attempts,
        deadline_s=settings.deadline_s, 
    ),
    circuit_breaker=CircuitBreaker(
        failure_threshold=settings.failure_threshold,  
        window_s=settings.window_s,      
        recovery_timeout_s=settings.recovery_timeout_s,  
        trip_on={  # какие ошибки учитываються при размыкании
            ErrorClass.SERVER_ERROR,
            ErrorClass.CONCURRENCY,
            ErrorClass.TRANSIENT,
        },
    ),
)

"""Application exceptions and FastAPI error handlers."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse


class NexusError(Exception):
    """Base application exception."""

    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    error_code: str = "internal_error"

    def __init__(self, message: str, status_code: int | None = None, error_code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code
        if error_code is not None:
            self.error_code = error_code


class AuthenticationError(NexusError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "authentication_failed"


class AuthorizationError(NexusError):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "forbidden"


class NotFoundError(NexusError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "not_found"


class ConflictError(NexusError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "conflict"


class ValidationError(NexusError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    error_code = "validation_error"


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers that avoid leaking sensitive internals."""

    @app.exception_handler(NexusError)
    async def nexus_error_handler(_request: Request, exc: NexusError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "error_code": exc.error_code},
        )

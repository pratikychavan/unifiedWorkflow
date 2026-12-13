from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler


class StaleRevisionError(Exception):
    """Raised when an OCC update fails due to a stale state revision."""

    def __init__(self, current_state: str, current_revision: int, message: str = "Stale revision"):
        self.current_state = current_state
        self.current_revision = current_revision
        self.message = message
        super().__init__(message)


class ConflictError(Exception):
    """Raised for governance conflicts (e.g. multiple automatic transitions)."""

    def __init__(self, message: str, details: dict | None = None):
        self.message = message
        self.details = details or {}
        super().__init__(message)


class ValidationFailedError(Exception):
    def __init__(self, message: str, details: dict | None = None):
        self.message = message
        self.details = details or {}
        super().__init__(message)


def custom_exception_handler(exc, context):
    if isinstance(exc, StaleRevisionError):
        return Response(
            {
                "detail": exc.message,
                "current_state": exc.current_state,
                "current_revision": exc.current_revision,
            },
            status=status.HTTP_409_CONFLICT,
        )
    if isinstance(exc, ConflictError):
        return Response(
            {"detail": exc.message, "details": exc.details},
            status=status.HTTP_409_CONFLICT,
        )
    if isinstance(exc, ValidationFailedError):
        return Response(
            {"detail": exc.message, "details": exc.details},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return exception_handler(exc, context)

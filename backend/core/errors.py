"""Domain exception hierarchy and HTTP mapping."""

from fastapi import status


class SellerOSError(Exception):
    """Base class for all domain errors."""

    code: int = 1
    http_status: int = status.HTTP_400_BAD_REQUEST
    message: str = "Something went wrong"

    def __init__(self, message: str | None = None, *, detail: object | None = None) -> None:
        self.message = message or self.message
        self.detail = detail
        super().__init__(self.message)


class NotFoundError(SellerOSError):
    code = 404
    http_status = status.HTTP_404_NOT_FOUND
    message = "Resource not found"


class ValidationError(SellerOSError):
    code = 422
    http_status = 422
    message = "Invalid request"


class PermissionError(SellerOSError):
    code = 403
    http_status = status.HTTP_403_FORBIDDEN
    message = "Permission denied"


class AuthenticationError(SellerOSError):
    code = 401
    http_status = status.HTTP_401_UNAUTHORIZED
    message = "Not authenticated"


class ExternalServiceError(SellerOSError):
    code = 502
    http_status = status.HTTP_502_BAD_GATEWAY
    message = "External service error"


class ExternalRateLimitError(SellerOSError):
    code = 429
    http_status = status.HTTP_429_TOO_MANY_REQUESTS
    message = "External service rate limit exceeded"


class NotConfiguredError(SellerOSError):
    code = 503
    http_status = status.HTTP_503_SERVICE_UNAVAILABLE
    message = "Service not configured"

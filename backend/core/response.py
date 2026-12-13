"""Unified API response envelope."""

from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    code: int = 0
    message: str = "ok"
    data: T | None = None
    request_id: str | None = None

    @classmethod
    def ok(cls, data: T | None = None, request_id: str | None = None) -> "ApiResponse[T]":
        return cls(code=0, message="ok", data=data, request_id=request_id)

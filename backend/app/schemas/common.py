from typing import Any

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    """Body of every HTTPException (FastAPI's default error shape)."""

    detail: str


class NotFoundBody(BaseModel):
    """200 body some indicator routes return for an unknown ticker (kept for compatibility)."""

    error: str


class RootResponse(BaseModel):
    message: str
    version: str


class HealthResponse(BaseModel):
    status: str = Field(description='"healthy", or "unhealthy" with detail on 503')
    detail: str | None = None


def errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    """`responses=` entry documenting HTTPException bodies for the given status codes."""
    return {code: {"model": ErrorDetail} for code in codes}

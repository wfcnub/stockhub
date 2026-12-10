import re
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field

INT32_MAX = 2_147_483_647
INT64_MAX = 9_223_372_036_854_775_807
NO_NUL_PATTERN = r"^[^\x00]*$"


def _reject_nul(value: str) -> str:
    if "\x00" in value:
        raise ValueError("NUL bytes are not allowed")
    return value


NoNulStr = Annotated[str, AfterValidator(_reject_nul)]

_INT_TEXT = re.compile(r"[+-]?\d+")


def _digits_only(value: Any) -> Any:
    # Pydantic's lax int also takes "0.0" or "1e3" from a query string; the schema says integer.
    if isinstance(value, str) and not _INT_TEXT.fullmatch(value.strip()):
        raise ValueError("must be an integer")
    return value


QueryInt = Annotated[int, BeforeValidator(_digits_only)]
# For an optional int query parameter: Annotated[int | None, Query(...), DIGITS_ONLY] = None
# (wrapping QueryInt in Optional would emit "ge"/"le" instead of minimum/maximum in OpenAPI).
DIGITS_ONLY = BeforeValidator(_digits_only)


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

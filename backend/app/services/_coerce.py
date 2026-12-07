"""Typed number coercion for detector events (`Dict[str, object]`), same result as int()/float()."""

from typing import SupportsFloat, SupportsIndex, SupportsInt


def as_int(value: object) -> int:
    if isinstance(value, (str, bytes, SupportsInt, SupportsIndex)):
        return int(value)
    raise TypeError(f"expected a number, got {type(value).__name__}")


def as_float(value: object) -> float:
    if isinstance(value, (str, bytes, SupportsFloat, SupportsIndex)):
        return float(value)
    raise TypeError(f"expected a number, got {type(value).__name__}")

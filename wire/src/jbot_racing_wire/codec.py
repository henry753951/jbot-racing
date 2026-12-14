import json
import math
from collections.abc import Mapping
from dataclasses import asdict, fields, is_dataclass
from typing import Any, get_type_hints


class WireError(ValueError):
    """Text that is not a valid record of the expected kind."""


def encode(record: object, registry: Mapping[str, type]) -> str:
    """One line of JSON: the record's fields plus its `type` name from `registry`."""
    for name, cls in registry.items():
        if type(record) is cls:
            assert is_dataclass(record)
            assert not isinstance(record, type)
            return json.dumps({"type": name, **asdict(record)}, separators=(",", ":"))
    raise TypeError(f"{type(record).__name__} is not in this registry")


def decode(text: str | bytes, registry: Mapping[str, type]) -> object:
    """The record `text` encodes. Raises WireError unless it names a type in `registry` and
    carries exactly that type's fields with the right JSON types; floats must be finite."""
    try:
        raw: Any = json.loads(text)
    except ValueError as error:
        raise WireError(f"not JSON: {error}") from None
    if not isinstance(raw, dict):
        raise WireError("not a JSON object")
    body: dict[str, object] = dict(raw)  # pyright: ignore[reportUnknownArgumentType]
    name = body.pop("type", None)
    cls = registry.get(name) if isinstance(name, str) else None
    if cls is None:
        raise WireError(f"unknown type {name!r}")
    hints = get_type_hints(cls)
    expected = [field.name for field in fields(cls)]
    if sorted(body) != sorted(expected):
        raise WireError(f"{name}: expected fields {expected}, got {sorted(body)}")
    return cls(**{key: _checked(body[key], hints[key], f"{name}.{key}") for key in expected})


def _checked(value: object, hint: object, where: str) -> object:
    if hint == (str | None):
        return None if value is None else _checked(value, str, where)
    if hint is bool and isinstance(value, bool):
        return value
    if hint is str and isinstance(value, str):
        return value
    if hint is int and isinstance(value, int) and not isinstance(value, bool):
        return value
    if (
        hint is float
        and isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
    ):
        return float(value)
    raise WireError(f"{where}: {value!r} is not a valid {getattr(hint, '__name__', hint)}")

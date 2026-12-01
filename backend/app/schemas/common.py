"""Shared Pydantic building blocks: text sanitization, size limits, partial-update helpers."""

import re
import unicodedata
from collections.abc import Iterable
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, Field

TAG_MAX_ITEMS = 30
TAG_MAX_LENGTH = 80

# Characters that can hide text from a human reviewer while still being read by an LLM:
# zero-width (U+200B-U+200F), word joiner (U+2060), BOM (U+FEFF), bidi controls
# (U+202A-U+202E, U+2066-U+2069).
_INVISIBLE_RE = re.compile("[​-‏⁠﻿‪-‮⁦-⁩]")
_KEPT_CONTROLS = {"\n", "\t"}


def sanitize_text(value: Any) -> Any:
    """Remove invisible, bidi and control characters (except newline and tab).

    Non-string values are returned unchanged so that Pydantic reports the type error.
    """
    if not isinstance(value, str):
        return value
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = _INVISIBLE_RE.sub("", value)
    return "".join(ch for ch in value if ch in _KEPT_CONTROLS or unicodedata.category(ch) != "Cc")


# Sanitization runs *before* the length constraints, so they apply to the cleaned text.
CleanStr = Annotated[str, BeforeValidator(sanitize_text)]
Tag = Annotated[CleanStr, Field(min_length=1, max_length=TAG_MAX_LENGTH)]
TagList = Annotated[list[Tag], Field(max_length=TAG_MAX_ITEMS)]


def reject_explicit_nulls(model: BaseModel, non_nullable: Iterable[str]) -> None:
    """Partial updates: omitting a field leaves it unchanged, but sending `null` explicitly is
    only allowed for nullable columns. Call from a `model_validator(mode="after")`."""
    for name in sorted(set(non_nullable) & model.model_fields_set):
        if getattr(model, name) is None:
            raise ValueError(f"{name} cannot be null")

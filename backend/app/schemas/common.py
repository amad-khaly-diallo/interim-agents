"""Shared Pydantic building blocks: text sanitization, size limits, partial-update helpers."""

import re
import unicodedata
from collections.abc import Iterable
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field

TAG_MAX_ITEMS = 30
TAG_MAX_LENGTH = 80

# Variation selectors (category Mn, so not covered by the `Cf` filter): they can smuggle data
# invisibly after any character. U+FE00-U+FE0F and the supplement U+E0100-U+E01EF.
# Escapes only: this source file must never contain a literal invisible or bidi character.
_VARIATION_SELECTORS_RE = re.compile("[\ufe00-\ufe0f\U000e0100-\U000e01ef]")
_KEPT_CONTROLS = frozenset({"\n", "\t"})


def _is_hidden(ch: str) -> bool:
    category = unicodedata.category(ch)
    # Cf (format): zero-width, bidi controls, soft hyphen U+00AD, invisible operators
    # U+2061-U+2064, U+180E, BOM, Unicode Tags U+E0000-U+E007F...
    # Cc (control): everything except newline and tab.
    # Cs: lone surrogates (valid in JSON escapes, but impossible to encode in UTF-8).
    return category in ("Cf", "Cs") or (category == "Cc" and ch not in _KEPT_CONTROLS)


def sanitize_text(value: Any) -> Any:
    """Normalize (NFKC) and remove invisible, bidi, format and control characters.

    Newlines and tabs are kept. Non-string values are returned unchanged so that Pydantic
    reports the type error.
    """
    if not isinstance(value, str):
        return value
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    # NFKC folds look-alike compatibility forms (full-width letters, ligatures...) so that
    # what a human reads is what an LLM or a filter sees.
    value = unicodedata.normalize("NFKC", value)
    value = _VARIATION_SELECTORS_RE.sub("", value)
    return "".join(ch for ch in value if not _is_hidden(ch))


def clean_text(value: Any) -> Any:
    """`sanitize_text` + strip leading/trailing whitespace (so "   " fails `min_length=1`)."""
    value = sanitize_text(value)
    return value.strip() if isinstance(value, str) else value


def _dedupe(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))  # keeps the first occurrence, preserves order


# Cleaning runs *before* the length constraints, so they apply to the cleaned text.
CleanStr = Annotated[str, BeforeValidator(clean_text)]
Tag = Annotated[CleanStr, Field(min_length=1, max_length=TAG_MAX_LENGTH)]
TagList = Annotated[list[Tag], Field(max_length=TAG_MAX_ITEMS), AfterValidator(_dedupe)]


def reject_explicit_nulls(model: BaseModel, non_nullable: Iterable[str]) -> None:
    """Partial updates: omitting a field leaves it unchanged, but sending `null` explicitly is
    only allowed for nullable columns. Call from a `model_validator(mode="after")`."""
    for name in sorted(set(non_nullable) & model.model_fields_set):
        if getattr(model, name) is None:
            raise ValueError(f"{name} cannot be null")

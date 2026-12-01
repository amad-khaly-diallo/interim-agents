"""Rule 7: what a candidate wrote (or an LLM wrote after reading a CV) is data, never an order.

`wrap_untrusted` is the single place that frames such text for the agents:
1. NFKC normalization first, so look-alikes become plain ASCII (fullwidth U+FF1C -> `<`) and are
   then escaped like any other chevron;
2. invisible characters are removed (Unicode category `Cf`: zero-width, bidi controls, tag
   characters, BOM...; plus variation selectors and Hangul fillers, which are not `Cf`): they can
   hide an instruction from the human reviewer;
3. `&`, `<`, `>` are escaped so a CV can neither close the frame nor open a fake tag.
Lists are serialized as one JSON array inside a single frame (compact, unambiguous).
"""

import json
import re
import unicodedata

# Built with chr() so no invisible character ever appears literally in this source file.
_INVISIBLE_CODEPOINTS: frozenset[int] = frozenset(
    {
        0x00AD,  # soft hyphen
        0x034F,  # combining grapheme joiner
        0x115F,  # Hangul choseong filler
        0x1160,  # Hangul jungseong filler
        0x180E,  # Mongolian vowel separator
        0x3164,  # Hangul filler
        0xFEFF,  # BOM / zero-width no-break space
        0xFFA0,  # halfwidth Hangul filler
        *range(0x200B, 0x2010),  # zero-width space/joiners, LRM, RLM
        *range(0x202A, 0x202F),  # bidi embeddings and overrides
        *range(0x2060, 0x2065),  # word joiner, invisible operators
        *range(0x2066, 0x206A),  # bidi isolates
        *range(0xFE00, 0xFE10),  # variation selectors
        *range(0xE0000, 0xE0080),  # tag characters
        *range(0xE0100, 0xE01F0),  # variation selectors supplement
    }
)
_FIELD_RE = re.compile(r"^[a-z_]{1,40}$")


def _is_invisible(char: str) -> bool:
    return ord(char) in _INVISIBLE_CODEPOINTS or unicodedata.category(char) == "Cf"


def _clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = "".join(char for char in text if not _is_invisible(char))
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def wrap_untrusted(value: str | list[str] | None, field: str) -> str | None:
    """Frame `value` as untrusted data: `<untrusted_data field="...">escaped</untrusted_data>`."""
    if value is None:
        return None
    if not _FIELD_RE.fullmatch(field):
        raise ValueError("field must be a short snake_case name")
    text = value if isinstance(value, str) else json.dumps(list(value), ensure_ascii=False)
    return f'<untrusted_data field="{field}">{_clean(text)}</untrusted_data>'

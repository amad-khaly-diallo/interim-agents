"""Text sanitization shared by every resource (anti prompt-injection hygiene)."""

import unicodedata
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError

from app.schemas.common import CleanStr, TagList, clean_text, sanitize_text
from tests.factories import make_client, make_mission

BACKEND = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("ab\U000e0049\U000e0067c", "abc"),  # Unicode Tags (invisible ASCII copy)
        ("cari\u00adste", "cariste"),  # soft hyphen
        ("ok\ufe0f\ufe00", "ok"),  # variation selectors
        ("a\U000e0100b", "ab"),  # variation selectors supplement
        ("x\u2061\u2062\u2063\u2064y", "xy"),  # invisible math operators
        ("m\u180en", "mn"),  # Mongolian vowel separator
        ("a\u200b\u200c\u200d\u2060\ufeffb", "ab"),  # zero-width, word joiner, BOM
        ("a\u202a\u202e\u2066\u2069b", "ab"),  # bidi controls
        ("Ｉｇｎｏｒｅ", "Ignore"),  # full-width -> NFKC
        ("ﬁchier", "fichier"),  # ligature -> NFKC
        ("l1\r\nl2\rl3\tfin\x00\x07\x1b", "l1\nl2\nl3\tfin"),  # controls, newlines kept
    ],
)
def test_sanitize_text(raw: str, expected: str) -> None:
    assert sanitize_text(raw) == expected


def test_sanitize_keeps_accents_and_non_strings() -> None:
    assert sanitize_text("Aéroport d'Orly — sûreté") == "Aéroport d'Orly — sûreté"
    assert sanitize_text(42) == 42


def test_clean_text_strips_outer_whitespace_only() -> None:
    assert clean_text("  Agent  de piste \n") == "Agent  de piste"


def test_clean_str_blank_fails_min_length() -> None:
    adapter = TypeAdapter(TagList)
    for blank in ("   ", "\u200b \u00ad", "\t\n"):
        with pytest.raises(ValidationError):
            adapter.validate_python([blank])
    assert TypeAdapter(CleanStr).validate_python("  x  ") == "x"


def test_tag_list_is_deduplicated_in_order() -> None:
    adapter = TypeAdapter(TagList)
    assert adapter.validate_python(["b", "a", "b ", "a\u200b", "c"]) == ["b", "a", "c"]


def test_blank_name_rejected_through_api(human_client: TestClient) -> None:
    assert (
        human_client.post("/clients", json={"name": "   ", "sector": "airport"}).status_code == 422
    )
    response = human_client.post(
        "/candidates",
        json={"first_name": "  ", "last_name": "Testeur", "email": "blank@example.com"},
    )
    assert response.status_code == 422


def test_api_applies_cleaning(human_client: TestClient) -> None:
    body = make_client(human_client, name="  Escale\U000e0041 Fictive\u00ad  ")
    assert body["name"] == "Escale Fictive"
    mission = make_mission(human_client, required_skills=["cariste", "cariste\ufe0f", " CACES "])
    assert mission["required_skills"] == ["cariste", "CACES"]


def _is_hidden_literal(ch: str) -> bool:
    code = ord(ch)
    return (
        unicodedata.category(ch) == "Cf" or 0xFE00 <= code <= 0xFE0F or 0xE0100 <= code <= 0xE01EF
    )


def test_source_contains_no_literal_invisible_characters() -> None:
    """Invisible / bidi characters must be written as escapes, never literally."""
    offenders = []
    for path in sorted(BACKEND.glob("**/*.py")):
        if ".venv" in path.parts:
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if any(_is_hidden_literal(ch) for ch in line):
                offenders.append(f"{path.relative_to(BACKEND)}:{lineno}")
    assert offenders == []

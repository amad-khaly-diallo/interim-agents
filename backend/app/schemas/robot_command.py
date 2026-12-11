"""Pydantic schemas for the reception kiosk commands (`/robot/commands`, `/kiosk/...`).

Input is a union discriminated on `command`; every model forbids extra fields. The sentence
displayed / spoken (`text`) is never an input: the server composes it
(`app.services.robot_commands.compose`).

- `greet`: exactly one of `interview_id` (today's interview: the server reads the first name in
  the database) or `name` (humans only: an agent never chooses a word spoken by the kiosk);
- `announce`: the only free text, restricted to Latin letters, digits and common punctuation;
  an agent's announce waits for a human approval.
"""

import re
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from app.models.robot_command import RobotCommandStatus, RobotCommandType
from app.schemas.common import CleanStr

NAME_MAX_LENGTH = 25
ANNOUNCE_MAX_LENGTH = 200

# Latin letters with their accents (Basic Latin, Latin-1 Supplement, Latin Extended-A), written
# as escapes. Other scripts are refused: no look-alike Cyrillic/Greek letters in a spoken name.
_LETTER = "A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u00ff\u0100-\u017f"
# A word: letters, possibly joined by ONE hyphen or apostrophe ("Jean-Pierre", "N'Golo").
_WORD = f"[{_LETTER}]+(?:['\\-][{_LETTER}]+)*"
# At most two words separated by ONE space ("Marie Claire").
_FIRST_NAME_RE = re.compile(f"{_WORD}(?: {_WORD})?")
_TYPOGRAPHIC_APOSTROPHE = "\u2019"

# Announce: Latin letters, ASCII digits, space and common punctuation, nothing else (no line or
# paragraph separator U+2028 / U+2029, no look-alike letters of other scripts, no `<` `>`).
# NFKC (run before) already turns no-break spaces into plain spaces.
_ANNOUNCE_PUNCTUATION = ".,;:!?'\u2019\"\u00ab\u00bb\\-()/%\u20ac&@"
_ANNOUNCE_RE = re.compile(f"[{_LETTER}0-9 {_ANNOUNCE_PUNCTUATION}]+")


def first_name_or_none(value: str) -> str | None:
    """The cleaned first name if it passes the filter (length and characters), else None.

    Used for the `name` field and for names read from the database (`greet` by interview).
    `value` must already be cleaned (`clean_text`).
    """
    value = value.replace(_TYPOGRAPHIC_APOSTROPHE, "'")
    if len(value) > NAME_MAX_LENGTH or not _FIRST_NAME_RE.fullmatch(value):
        return None
    return value


def _check_first_name(value: str) -> str:
    checked = first_name_or_none(value)
    if checked is None:
        raise ValueError(
            "name must be a first name of at most two words: Latin letters, single spaces, "
            "hyphens or apostrophes only"
        )
    return checked


def _check_announce(value: str) -> str:
    if not _ANNOUNCE_RE.fullmatch(value):
        raise ValueError(
            "text must be a single line of Latin letters, digits, spaces and common punctuation"
        )
    return value


# `CleanStr` runs first (NFKC + removal of invisible characters), then the length and format.
FirstName = Annotated[
    CleanStr, Field(min_length=1, max_length=NAME_MAX_LENGTH), AfterValidator(_check_first_name)
]
AnnounceText = Annotated[
    CleanStr,
    Field(min_length=1, max_length=ANNOUNCE_MAX_LENGTH),
    AfterValidator(_check_announce),
]


class RobotDestination(StrEnum):
    """Fixed places of the agency (French labels in `robot_commands.DESTINATION_LABELS`)."""

    ACCUEIL = "accueil"
    SALLE_ATTENTE = "salle_attente"
    SALLE_ENTRETIEN_1 = "salle_entretien_1"
    SALLE_ENTRETIEN_2 = "salle_entretien_2"
    BUREAU_RECRUTEMENT = "bureau_recrutement"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GreetPayload(_Strict):
    """Exactly one of `interview_id` (agents and humans) or `name` (humans only)."""

    interview_id: Annotated[int, Field(ge=1)] | None = None
    name: FirstName | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> "GreetPayload":
        if (self.interview_id is None) == (self.name is None):
            raise ValueError("greet needs exactly one of interview_id or name")
        return self


class GuidePayload(_Strict):
    destination: RobotDestination


class AnnouncePayload(_Strict):
    text: AnnounceText


class IdlePayload(_Strict):
    """No field: `{}` or no payload at all."""


class GreetCommand(_Strict):
    command: Literal["greet"]
    payload: GreetPayload


class GuideCommand(_Strict):
    command: Literal["guide"]
    payload: GuidePayload


class AnnounceCommand(_Strict):
    command: Literal["announce"]
    payload: AnnouncePayload


class IdleCommand(_Strict):
    command: Literal["idle"]
    payload: IdlePayload | None = None


RobotCommandCreate = Annotated[
    GreetCommand | GuideCommand | AnnounceCommand | IdleCommand, Field(discriminator="command")
]


class RobotCommandRead(BaseModel):
    """Dashboard view. `payload_json` and `text` are plain text, never HTML."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    command: RobotCommandType
    payload_json: dict[str, Any]
    text: str
    status: RobotCommandStatus
    created_by: str
    created_at: datetime
    completed_at: datetime | None
    approval_id: int | None


class KioskCommandRead(BaseModel):
    """Kiosk view: what to say / where to go. Never `created_by` nor the raw payload."""

    id: int
    command: RobotCommandType
    text: str
    destination: RobotDestination | None = None
    created_at: datetime


class KioskStatusUpdate(_Strict):
    status: Literal["done", "failed"]


class KioskStatusRead(BaseModel):
    id: int
    status: RobotCommandStatus
    completed_at: datetime | None

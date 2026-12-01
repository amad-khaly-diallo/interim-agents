"""Pseudonymization of CV text before it reaches an agent (best effort).

Agents do not need the identity of a candidate (messages go through the API by id), and the
scoring must not see personal characteristics (bias, AI Act). Replaced, in this order: the
candidate's own email, any email, French social security numbers (NIR), French and
international phone numbers, birth dates, ages, postal addresses, then the candidate's name and
first name. Regexes are deliberately prudent: "5 ans d'expérience" must stay readable.
"""

import re

FIRST_NAME = "[prénom]"
LAST_NAME = "[nom]"
EMAIL = "[email]"
PHONE = "[téléphone]"
BIRTH_DATE = "[date de naissance]"
AGE = "[âge]"
NIR = "[numéro de sécurité sociale]"
ADDRESS = "[adresse]"

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

# NIR: sex (1|2), year, month, department (or 2A/2B), commune, order, optional 2-digit key.
_NIR_RE = re.compile(
    r"(?<![\w])[12]\s?\d{2}\s?\d{2}\s?(?:\d{2}|2[AB])\s?\d{3}\s?\d{3}(?:\s?\d{2})?(?!\d)",
    re.IGNORECASE,
)

# French numbers: 0X XX XX XX XX or +33 / 0033 (optionally "(0)"), separated by nothing,
# spaces, dots or dashes. Not inside a longer run of digits.
_PHONE_FR_RE = re.compile(
    r"(?<![\w+])(?:(?:\+|00)33[\s.\-]?(?:\(0\)[\s.\-]?)?|0)[1-9](?:[\s.\-]?\d{2}){4}(?!\d)"
)
# Other international numbers: +CC followed by 6 to 12 digits, with optional separators.
_PHONE_INTL_RE = re.compile(r"(?<![\w+])\+\d{2,3}(?:[\s.\-]?\d){6,12}(?!\d)")

_MONTHS = (
    "janvier|février|fevrier|mars|avril|mai|juin|juillet|août|aout|septembre|octobre|"
    "novembre|décembre|decembre"
)
_DATE = rf"(?:\d{{1,2}}[/.\-]\d{{1,2}}[/.\-]\d{{2,4}}|\d{{1,2}}(?:er)?\s+(?:{_MONTHS})\s+\d{{4}})"
# Only a date right after "né le", "née le", "né(e) le" or "date de naissance :".
_BIRTH_RE = re.compile(
    rf"(?P<prefix>\b(?:n[ée]e?(?:\(e\))?\s+le|date\s+de\s+naissance\s*:?)\s*){_DATE}",
    re.IGNORECASE,
)

# Age: after "âgé(e) de" / "âge :", or "NN ans" standing alone between commas, parentheses,
# dashes or line boundaries ("Camille, 34 ans, cariste"). "5 ans d'expérience" is kept.
_AGE_AFTER_WORD_RE = re.compile(
    r"(?P<prefix>\b(?:[âa]g[ée]e?(?:\(e\))?\s+de|[âa]ge\s*:)\s*)\d{1,3}\s*ans\b", re.IGNORECASE
)
_AGE_ALONE_RE = re.compile(
    r"(?P<prefix>(?:^|[,(\-–]|\n)\s*)(?:1[6-9]|[2-9]\d)\s*ans(?=\s*(?:[,.)\-–;]|$))",
    re.IGNORECASE | re.MULTILINE,
)

_STREET_TYPES = r"rue|avenue|av\.|boulevard|bd|allée|allee|chemin|impasse|place|quai|route"
# Number (+ bis/ter) + street type + words, up to the end of line, a comma or a postal code.
_STREET_RE = re.compile(
    rf"(?<![\w])\d{{1,4}}\s*(?:bis|ter)?,?\s+(?:{_STREET_TYPES})(?![\w])[^\n\d,;]*",
    re.IGNORECASE,
)
# Postal code followed by a capitalized city name ("69003 Lyon", "95700 Roissy-en-France").
_POSTCODE_CITY_RE = re.compile(r"(?<![\w])\d{5}(?!\d)\s+[A-ZÀ-Ý][\w'\-]*(?:[ \-][A-ZÀ-Ý][\w'\-]*)*")


def _replace_word(text: str, word: str, placeholder: str) -> str:
    word = word.strip()
    if not word:
        return text
    pattern = re.compile(rf"(?<!\w){re.escape(word)}(?!\w)", re.IGNORECASE)
    return pattern.sub(placeholder, text)


def _keep_prefix(placeholder: str):
    return lambda match: f"{match.group('prefix')}{placeholder}"


def anonymize_cv(
    text: str | None,
    *,
    first_name: str | None = None,
    last_name: str | None = None,
    email: str | None = None,
) -> str | None:
    if text is None:
        return None
    if email:
        text = _replace_word(text, email, EMAIL)
    text = _EMAIL_RE.sub(EMAIL, text)
    text = _NIR_RE.sub(NIR, text)
    text = _PHONE_FR_RE.sub(PHONE, text)
    text = _PHONE_INTL_RE.sub(PHONE, text)
    text = _BIRTH_RE.sub(_keep_prefix(BIRTH_DATE), text)
    text = _AGE_AFTER_WORD_RE.sub(_keep_prefix(AGE), text)
    text = _AGE_ALONE_RE.sub(_keep_prefix(AGE), text)
    text = _STREET_RE.sub(lambda m: ADDRESS + (" " if m.group(0).endswith(" ") else ""), text)
    text = _POSTCODE_CITY_RE.sub(ADDRESS, text)
    # Each part of a compound name too ("Jean-Pierre" -> "Jean", "Pierre").
    for name, placeholder in ((last_name, LAST_NAME), (first_name, FIRST_NAME)):
        if not name:
            continue
        text = _replace_word(text, name, placeholder)
        for part in re.split(r"[\s\-']+", name):
            if len(part) >= 3:
                text = _replace_word(text, part, placeholder)
    return text

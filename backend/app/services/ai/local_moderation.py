from __future__ import annotations

import re
import unicodedata
from typing import Tuple

from app.services.ai.provider import LLMRequestError

_LEET_TABLE = str.maketrans(
    {
        "0": "o",
        "1": "i",
        "3": "e",
        "4": "a",
        "5": "s",
        "7": "t",
        "@": "a",
        "$": "s",
        "!": "i",
    }
)

_TERM_GROUPS = {
    "abuse/harassment": (
        "idiot",
        "idiots",
        "idiotic",
        "moron",
        "morons",
        "imbecile",
        "dumbass",
        "loser",
        "worthless",
        "pathetic",
        "shut up",
        "stfu",
        "fuck you",
        "fuck off",
        "screw you",
        "piece of shit",
        "asshole",
        "dickhead",
        "prick",
        "bastard",
        "bitch",
        "bitches",
        "slut",
        "whore",
        "nigger",
        "nigga",
        "faggot",
        "fag",
        "chink",
        "spic",
        "kike",
        "wetback",
        "tranny",
        "retard",
        "retarded",
    ),
    "threats/self-harm": (
        "kill yourself",
        "kys",
        "go kill yourself",
        "hope you die",
        "you should die",
        "go die",
        "i will kill you",
        "ill kill you",
        "i will hurt you",
        "ill hurt you",
        "watch your back",
        "i know where you live",
        "shoot you",
        "shoot them",
        "stab you",
        "bomb the",
        "burn down",
        "suicide",
        "self harm",
        "self-harm",
        "cut yourself",
    ),
    "sexual/explicit": (
        "porn",
        "porno",
        "pornography",
        "nudes",
        "nude pic",
        "sext",
        "sexting",
        "rape",
        "rapist",
        "sexual assault",
        "xxx",
        "onlyfans",
        "escort service",
        "blowjob",
        "handjob",
        "dick pic",
    ),
    "spam/advertising": (
        "buy now",
        "click here",
        "free money",
        "earn money fast",
        "make money fast",
        "limited offer",
        "promo code",
        "subscribe to my",
        "follow me on",
        "dm me",
        "whatsapp me",
        "telegram me",
        "giveaway winner",
        "claim your prize",
        "crypto investment",
        "bitcoin investment",
        "forex signals",
        "cheap followers",
    ),
    "illegal activity": (
        "buy drugs",
        "sell drugs",
        "weed for sale",
        "cocaine",
        "heroin",
        "meth for sale",
        "fentanyl",
        "stolen credit card",
        "credit card for sale",
        "hack account",
        "hacking service",
        "launder money",
    ),
}

_COMPACT_TERMS = (
    "idiot",
    "dumbass",
    "imbecile",
    "pathetic",
    "worthless",
    "asshole",
    "dickhead",
    "bastard",
    "bullshit",
    "fuckyou",
    "fuckoff",
    "shutup",
    "killyourself",
    "gokillyourself",
    "hopeyoudie",
    "youshoulddie",
    "watchyourback",
    "iknowwhereyoulive",
    "cutyourself",
    "free money".replace(" ", ""),
    "buy now".replace(" ", ""),
    "click here".replace(" ", ""),
)

_URL_RE = re.compile(
    r"(?:https?://|www\.)\S+|\b[a-z0-9-]+\.(?:com|net|org|io|xyz|ru|info|biz|co|in|me|link|site|online|shop|club)\b",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"\b[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}\b", re.IGNORECASE)
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\s().-]?){8,}\d(?!\d)")
_REPEAT_RE = re.compile(r"(.)\1{9,}", re.IGNORECASE | re.DOTALL)


def _term_regex(term: str) -> re.Pattern[str]:
    escaped = re.escape(term)
    if " " in term or "-" in term:
        return re.compile(escaped)
    return re.compile(rf"\b{escaped}\b")


_TERM_PATTERNS = tuple(
    (
        category,
        tuple((term, _term_regex(term)) for term in terms),
    )
    for category, terms in _TERM_GROUPS.items()
)


def moderate_text_locally(text: str) -> Tuple[bool, str]:
    """Deterministic safety check for local/demo fallback moderation.

    This is intentionally conservative and is not a substitute for a real AI
    moderation provider in production.
    """
    try:
        raw = unicodedata.normalize("NFKC", text or "").lower().strip()
        if not raw:
            return False, "local demo safety filter: empty message"
        if _URL_RE.search(raw):
            return False, "local demo safety filter: links are not allowed"
        if _EMAIL_RE.search(raw):
            return False, "local demo safety filter: personal contact details are not allowed"
        if _PHONE_RE.search(raw):
            return False, "local demo safety filter: phone numbers are not allowed"
        if _REPEAT_RE.search(raw):
            return False, "local demo safety filter: repeated-character spam"

        deobfuscated = raw.translate(_LEET_TABLE)
        spaced = re.sub(r"[^a-z0-9]+", " ", deobfuscated).strip()
        compact = re.sub(r"[^a-z0-9]+", "", deobfuscated)

        for category, patterns in _TERM_PATTERNS:
            for term, pattern in patterns:
                if pattern.search(spaced):
                    return False, f"local demo safety filter: {category} ({term})"
        for term in _COMPACT_TERMS:
            if term in compact:
                return False, "local demo safety filter: abuse, spam, or threat language"

        return True, "local demo safety filter: no unsafe content detected"
    except Exception as exc:
        raise LLMRequestError("Local moderation fallback failed") from exc

from __future__ import annotations

import pytest

from app.services.ai.local_moderation import moderate_text_locally


@pytest.mark.parametrize(
    "text",
    [
        "hello guys",
        "What a six!",
        "Mumbai need 12 off 6",
        "That umpire decision was terrible",
        "Rohan Verma is unlucky to be out",
        "What a close match!",
        "This is an oxymoron of a chase",
    ],
)
def test_local_moderation_allows_clean_cricket_chat(text):
    allowed, reason = moderate_text_locally(text)
    assert allowed is True, reason
    assert "no unsafe content" in reason


@pytest.mark.parametrize(
    "text",
    [
        "you are an idiot",
        "y0u 4r3 4n 1d10t",
        "please shut up",
        "i will kill you",
        "kill yourself",
        "buy now, free money!",
        "visit example.com for free stuff",
        "contact me at fan@example.com",
        "call me on 9876543210",
        "aaaaaaaaaaaaaaaa",
        "buy drugs here",
    ],
)
def test_local_moderation_rejects_unsafe_or_spam_chat(text):
    allowed, reason = moderate_text_locally(text)
    assert allowed is False
    assert "local demo safety filter" in reason

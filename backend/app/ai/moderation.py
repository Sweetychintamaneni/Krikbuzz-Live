import logging
import re

from app.ai.gemini_client import generate_text


logger = logging.getLogger(__name__)
_BLOCKED_TERMS = {
    "asshole", "bastard", "bitch", "cunt", "dumbass", "fuck",
    "idiot", "moron", "shit", "stupid",
}


def moderation_reason(
    text: str,
    api_key: str = "",
    model: str = "gemini-3.8-flash",
) -> str | None:
    normalized = re.sub(r"[^a-z0-9]+", " ", text.lower()).split()
    if any(term in normalized for term in _BLOCKED_TERMS):
        return "Message contains abusive language."
    if re.search(r"(.)\1{12,}", text):
        return "Message contains repeated characters."

    if not api_key:
        return None

    prompt = f"""Classify this live sports chat message for abuse, harassment, hate, threats, or sexual content.
Reply with exactly BLOCK or ALLOW. Treat quoted or targeted abusive language as BLOCK.

Message:
{text}
"""
    try:
        verdict = generate_text(prompt, api_key, model)
    except Exception:
        logger.exception("Gemini chat moderation failed; using local moderation rules")
        return None

    if verdict and verdict.strip().upper() == "BLOCK":
        return "Message was blocked by chat moderation."
    return None
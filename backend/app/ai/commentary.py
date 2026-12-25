
import logging
from typing import Any

from app.ai.gemini_client import generate_text
from app.simulator.ball_generator import commentary_for_delivery


logger = logging.getLogger(__name__)


def generate_ball_commentary(
    ball: dict[str, Any],
    api_key: str = "",
    model: str = "gemini-3.8-flash",
) -> str:
    """Generate short cricket commentary with a safe rule-based fallback."""

    fallback = commentary_for_delivery(ball)

    if not api_key:
        return fallback

    prompt = f"""
You are a professional cricket commentator.

Write one short, exciting English cricket commentary sentence
for the following delivery.

Verified delivery data:
- Batter runs: {ball.get("batter_runs", 0)}
- Extras: {ball.get("extras", 0)}
- Total runs: {ball.get("total_runs", 0)}
- Extra type: {ball.get("extra_type")}
- Wicket: {ball.get("wicket", False)}
- Over: {ball.get("over", "unknown")}

Rules:
1. Use only the supplied delivery information.
2. Never invent player names or player statistics.
3. Do not invent bowling or batting details.
4. If it is a wicket, clearly mention the wicket.
5. Keep the commentary to one sentence.
6. Return commentary only.
"""

    try:
        result = generate_text(prompt, api_key, model)
        return result or fallback
    except Exception:
        logger.exception("Gemini ball commentary failed for sequence %s", ball.get("seq"))
        return fallback

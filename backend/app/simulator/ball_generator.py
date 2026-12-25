import random
from typing import Any


def make_delivery(sequence_hint: int) -> dict[str, Any]:
    """Create a plausible delivery; extras do not advance the legal-ball count."""
    rng = random.Random(sequence_hint * 7919)
    outcome = rng.choices(
        ["dot", "single", "two", "three", "four", "six", "wide", "noball", "wicket"],
        weights=[34, 30, 8, 2, 14, 5, 3, 2, 2],
        k=1,
    )[0]
    if outcome == "wide":
        return {"batter_runs": 0, "extras": 1, "extra_type": "wide", "legal_ball": False, "wicket": False}
    if outcome == "noball":
        return {"batter_runs": 0, "extras": 1, "extra_type": "no_ball", "legal_ball": False, "wicket": False}
    if outcome == "wicket":
        return {"batter_runs": 0, "extras": 0, "extra_type": None, "legal_ball": True, "wicket": True}
    runs = {"dot": 0, "single": 1, "two": 2, "three": 3, "four": 4, "six": 6}[outcome]
    return {"batter_runs": runs, "extras": 0, "extra_type": None, "legal_ball": True, "wicket": False}


def commentary_for_delivery(ball: dict[str, Any]) -> str:
    if ball["wicket"]:
        return "Wicket! The batter is dismissed."
    if ball["extra_type"] == "wide":
        return "Wide down the leg side; one extra run."
    if ball["extra_type"] == "no_ball":
        return "No-ball called; one extra run and the delivery must be re-bowled."
    runs = ball["batter_runs"]
    if runs == 0:
        return "A dot ball, confidently defended."
    if runs == 1:
        return "They take a quick single."
    if runs in (2, 3):
        return f"They run hard and collect {runs} runs."
    return f"Excellent contact: {runs} runs from the delivery."
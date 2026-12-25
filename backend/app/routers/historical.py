import json
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query


router = APIRouter(
    prefix="/api/historical",
    tags=["Historical IPL"]
)

DATASET_DIR = Path(__file__).resolve().parents[3] / "database" / "dataset" / "raw"


@lru_cache(maxsize=1)
def load_match_index():
    if not DATASET_DIR.exists():
        raise RuntimeError(f"Dataset directory not found: {DATASET_DIR}")

    matches = {}

    for file_path in DATASET_DIR.glob("*.json"):
        try:
            with file_path.open("r", encoding="utf-8") as file:
                data = json.load(file)

            info = data["info"]
            outcome = info.get("outcome", {})
            teams = list(info.get("players", {}).keys())
            dates = info.get("dates", [])

            matches[file_path.stem] = {
                "match_id": file_path.stem,
                "date": dates[0] if dates else None,
                "season": info.get("season"),
                "match_type": info.get("match_type"),
                "teams": teams,
                "venue": info.get("venue"),
                "city": info.get("city"),
                "event": info.get("event", {}).get("name")
                    if isinstance(info.get("event"), dict) else None,
                "winner": outcome.get("winner"),
                "data_file": file_path
            }

        except (json.JSONDecodeError, KeyError, OSError):
            continue

    return matches


@router.get("/matches")
def historical_matches(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    team: str | None = Query(default=None),
    season: str | None = Query(default=None)
):
    matches = list(load_match_index().values())

    if team:
        matches = [
            match for match in matches
            if any(team.lower() in name.lower() for name in match["teams"])
        ]

    if season:
        matches = [
            match for match in matches
            if str(match["season"] or "").startswith(season)
            or str(match["date"] or "").startswith(season)
        ]

    matches.sort(key=lambda match: match["date"] or "", reverse=True)

    total = len(matches)
    selected = matches[offset:offset + limit]

    results = [
        {key: value for key, value in match.items() if key != "data_file"}
        for match in selected
    ]

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "matches": results
    }


@router.get("/matches/{match_id}")
def historical_match_detail(match_id: str):
    match = load_match_index().get(match_id)

    if match is None:
        raise HTTPException(status_code=404, detail="Historical match not found.")

    with match["data_file"].open("r", encoding="utf-8") as file:
        data = json.load(file)

    return {
        "match_id": match_id,
        "info": data["info"],
        "innings": data["innings"]
    }


@router.get("/matches/{match_id}/scorecard")
def historical_scorecard(match_id: str):
    match = load_match_index().get(match_id)

    if match is None:
        raise HTTPException(status_code=404, detail="Historical match not found.")

    with match["data_file"].open("r", encoding="utf-8") as file:
        data = json.load(file)

    scorecards = []

    for inning in data["innings"]:
        deliveries = []

        for over in inning["overs"]:
            for ball in over["deliveries"]:
                deliveries.append({
                    **ball,
                    "over_number": over["over"] + 1
                })

        scorecards.append({
            "team": inning["team"],
            "total_deliveries": len(deliveries),
            "deliveries": deliveries
        })

    return {
        "match_id": match_id,
        "scorecards": scorecards
    }

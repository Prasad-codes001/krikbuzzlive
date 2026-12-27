from __future__ import annotations

import json
from typing import Optional

from sqlalchemy.orm import Session

from app.models import Ball, Match
from app.serializers import serialize_ball, serialize_match, leaderboard_entries


def _compact_ball(b: dict) -> dict:
    return {
        "seq": b["seq"],
        "innings": b["innings"],
        "over": b["overLabel"],
        "batter": b["batter"],
        "bowler": b["bowler"],
        "runs": b["runs"],
        "extras": b["extras"],
        "extraType": b["extraType"],
        "isWicket": b["isWicket"],
        "wicketType": b["wicketType"],
        "dismissedBatter": b["dismissedBatter"],
        "score": b["scoreLabel"],
        "commentary": b["commentary"],
    }


def build_match_facts(db: Session, match: Match, recent_count: int = 12) -> dict:
    """Build a compact, database-grounded fact sheet for the LLM."""
    summary = serialize_match(db, match)
    innings_facts = []
    for inn in summary.get("innings", []):
        batters = sorted(
            inn.get("batting", []), key=lambda r: (-r.get("runs", 0), r.get("balls", 0))
        )[:4]
        bowlers = sorted(
            inn.get("bowling", []),
            key=lambda r: (-r.get("wickets", 0), r.get("runs", 0)),
        )[:4]
        innings_facts.append(
            {
                "number": inn["number"],
                "team": inn["team"],
                "runs": inn["runs"],
                "wickets": inn["wickets"],
                "overs": inn["overs"],
                "runRate": inn["runRate"],
                "target": inn.get("target"),
                "extras": inn.get("extras"),
                "topScorers": [
                    {
                        "name": r["name"],
                        "runs": r["runs"],
                        "balls": r["balls"],
                        "fours": r["fours"],
                        "sixes": r["sixes"],
                        "dismissal": r["dismissal"],
                    }
                    for r in batters
                ],
                "topBowlers": [
                    {
                        "name": r["name"],
                        "overs": r["overs"],
                        "runs": r["runs"],
                        "wickets": r["wickets"],
                        "economy": r["economy"],
                    }
                    for r in bowlers
                ],
                "fallOfWickets": inn.get("fallOfWickets", []),
                "highlights": inn.get("highlights", []),
            }
        )

    recent_rows = (
        db.query(Ball)
        .filter(Ball.match_id == match.id)
        .order_by(Ball.seq.desc())
        .limit(recent_count)
        .all()
    )
    recent_rows = list(reversed(recent_rows))
    # Commentary may come from AI table; serialize_ball fallback is ball.commentary
    recent = [_compact_ball(serialize_ball(b)) for b in recent_rows]

    return {
        "match": {
            "id": match.id,
            "title": match.title,
            "series": match.series,
            "format": match.format,
            "venue": match.venue,
            "status": summary["status"],
            "statusText": summary.get("statusText"),
            "result": summary.get("result"),
            "toss": match.toss,
            "teams": {
                "teamA": summary["teamA"],
                "teamB": summary["teamB"],
            },
            "lastSeq": summary["lastSeq"],
        },
        "current": {
            "innings": summary.get("currentInnings"),
            "battingTeam": summary.get("battingTeam"),
            "bowlingTeam": summary.get("bowlingTeam"),
            "score": summary.get("scoreText"),
            "runs": summary.get("runs"),
            "wickets": summary.get("wickets"),
            "overs": summary.get("overs"),
            "runRate": summary.get("runRate"),
            "target": summary.get("target"),
            "requiredRunRate": summary.get("requiredRunRate"),
            "runsNeeded": summary.get("runsNeeded"),
            "ballsRemaining": summary.get("ballsRemaining"),
            "striker": summary.get("striker"),
            "nonStriker": summary.get("nonStriker"),
            "bowler": summary.get("bowler"),
        },
        "innings": innings_facts,
        "recentBalls": recent,
    }


def build_ball_facts(db: Session, match_id: str, seq: int) -> Optional[dict]:
    match = db.query(Match).filter(Match.id == match_id).first()
    ball = (
        db.query(Ball)
        .filter(Ball.match_id == match_id, Ball.seq == seq)
        .first()
    )
    if not match or not ball:
        return None
    from app.cricket import classify_delivery

    kind, _ = classify_delivery(
        ball.runs, ball.extras, bool(ball.is_wicket), ball.extra_type
    )
    ball_facts = {
        "innings": ball.innings,
        "over": f"{ball.over_number}.{ball.ball_number}",
        "batter": ball.batter,
        "bowler": ball.bowler,
        "runsOffBat": ball.runs,
        "scoreAfter": f"{ball.total_runs}/{ball.total_wickets}",
        "kind": kind,
    }
    if ball.non_striker:
        ball_facts["nonStriker"] = ball.non_striker
    if ball.extras:
        ball_facts["extras"] = ball.extras
    if ball.extra_type:
        ball_facts["extraType"] = ball.extra_type
    if ball.is_wicket:
        ball_facts["isWicket"] = True
        if ball.wicket_type:
            ball_facts["wicketType"] = ball.wicket_type
        if ball.dismissed_batter:
            ball_facts["dismissedBatter"] = ball.dismissed_batter
    return {
        "match": f"{match.team_a_name} vs {match.team_b_name}",
        "ball": ball_facts,
    }


def build_innings_facts(db: Session, match_id: str, innings: int) -> Optional[dict]:
    match = db.query(Match).filter(Match.id == match_id).first()
    if not match:
        return None
    facts = build_match_facts(db, match, recent_count=6)
    inn = next((i for i in facts["innings"] if i["number"] == innings), None)
    if not inn:
        return None
    return {
        "match": facts["match"],
        "innings": inn,
        "recentBalls": [b for b in facts["recentBalls"] if b["innings"] == innings][-6:],
    }

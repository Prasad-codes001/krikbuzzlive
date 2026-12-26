from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional

from sqlalchemy.orm import Session

from app.cricket import classify_delivery
from app.models import AICommentary, Ball, InningsSummary, Match, Prediction, User


def iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def overs_string(legal_balls: int) -> str:
    return f"{legal_balls // 6}.{legal_balls % 6}"


def _innings_team_side(match: Match, innings: int) -> str:
    # Team A bats first, Team B chases.
    return "A" if innings % 2 == 1 else "B"


def _squad_for_side(match: Match, side: str) -> List[str]:
    return list(match.squad_a or []) if side == "A" else list(match.squad_b or [])


def _team_name_for_side(match: Match, side: str) -> str:
    return match.team_a_name if side == "A" else match.team_b_name


def _team_short_for_side(match: Match, side: str) -> str:
    return match.team_a_short if side == "A" else match.team_b_short


def serialize_ball(ball: Ball, commentary_override: Optional[str] = None) -> dict:
    kind, badge = classify_delivery(
        ball.runs, ball.extras, bool(ball.is_wicket), ball.extra_type
    )
    commentary = commentary_override or ball.commentary or ""
    return {
        "id": ball.id,
        "seq": int(ball.seq),
        "matchId": ball.match_id,
        "innings": int(ball.innings),
        "over": int(ball.over_number),
        "ball": int(ball.ball_number),
        "overLabel": f"{ball.over_number}.{ball.ball_number}",
        "runs": int(ball.runs),
        "extras": int(ball.extras),
        "extraType": ball.extra_type,
        "isLegal": bool(ball.is_legal),
        "isWicket": bool(ball.is_wicket),
        "wicketType": ball.wicket_type,
        "dismissedBatter": ball.dismissed_batter,
        "batter": ball.batter,
        "nonStriker": ball.non_striker,
        "bowler": ball.bowler,
        "commentary": commentary,
        "timestamp": iso(ball.created_at),
        "badge": badge,
        "kind": kind,
        "totalRuns": int(ball.total_runs),
        "totalWickets": int(ball.total_wickets),
        "scoreLabel": f"{ball.total_runs}/{ball.total_wickets}",
    }


def serialized_balls_with_commentary(db: Session, match_id: str, since: int = 0) -> List[dict]:
    balls = (
        db.query(Ball)
        .filter(Ball.match_id == match_id, Ball.seq > since)
        .order_by(Ball.seq.asc())
        .all()
    )
    if not balls:
        return []
    seqs = [b.seq for b in balls]
    ai_rows = (
        db.query(AICommentary)
        .filter(
            AICommentary.match_id == match_id,
            AICommentary.ball_seq.in_(seqs),
            AICommentary.status == "completed",
        )
        .all()
    )
    ai_map = {r.ball_seq: r.commentary_text for r in ai_rows if r.commentary_text}
    return [serialize_ball(b, ai_map.get(b.seq)) for b in balls]


def _build_innings_payload(
    match: Match,
    innings_number: int,
    innings_balls: List[Ball],
    summary: Optional[InningsSummary],
    is_current: bool,
    completed: bool,
) -> dict:
    side = _innings_team_side(match, innings_number)
    team_name = _team_name_for_side(match, side)
    team_short = _team_short_for_side(match, side)
    squad = _squad_for_side(match, side)
    bowling_squad = _squad_for_side(match, "B" if side == "A" else "A")

    runs = sum(b.runs + b.extras for b in innings_balls)
    wickets = sum(1 for b in innings_balls if b.is_wicket)
    legal_balls = sum(1 for b in innings_balls if b.is_legal)

    extras_breakdown = {
        "total": sum(b.extras for b in innings_balls),
        "wides": sum(b.extras for b in innings_balls if b.extra_type == "wide"),
        "noBalls": sum(b.extras for b in innings_balls if b.extra_type == "no_ball"),
        "byes": sum(b.extras for b in innings_balls if b.extra_type == "bye"),
        "legByes": sum(b.extras for b in innings_balls if b.extra_type == "leg_bye"),
        "penalties": 0,
    }

    # Batting rows in squad order (plus any unexpected names after).
    order: List[str] = list(squad)
    for b in innings_balls:
        if b.batter and b.batter not in order:
            order.append(b.batter)
    if is_current and not completed:
        for nm in (match.striker, match.non_striker):
            if nm and nm not in order:
                order.append(nm)

    appeared = set()
    for b in innings_balls:
        if b.batter:
            appeared.add(b.batter)
    if is_current and not completed:
        for nm in (match.striker, match.non_striker):
            if nm:
                appeared.add(nm)

    dismissed: Dict[str, dict] = {}
    for b in innings_balls:
        if b.is_wicket and b.dismissed_batter:
            dismissed[b.dismissed_batter] = {
                "type": b.wicket_type or "out",
                "bowler": b.bowler,
            }

    batting_rows = []
    for name in order:
        if name not in appeared:
            continue
        batter_balls = [b for b in innings_balls if b.batter == name]
        batter_runs = sum(b.runs for b in batter_balls)
        balls_faced = sum(
            1 for b in batter_balls if b.is_legal or b.extra_type == "no_ball"
        )
        fours = sum(1 for b in batter_balls if b.runs == 4 and not b.extra_type)
        sixes = sum(1 for b in batter_balls if b.runs == 6 and not b.extra_type)
        is_out = name in dismissed
        is_not_out = not is_out
        if is_out:
            info = dismissed[name]
            wtype = info["type"]
            if wtype == "run out":
                dismissal = "run out"
            else:
                dismissal = f"{wtype} b {info['bowler']}" if info.get("bowler") else wtype
        else:
            dismissal = "not out"
        strike_rate = round((batter_runs / balls_faced) * 100, 1) if balls_faced > 0 else None
        batting_rows.append(
            {
                "name": name,
                "dismissal": dismissal,
                "runs": batter_runs,
                "balls": balls_faced,
                "fours": fours,
                "sixes": sixes,
                "strikeRate": strike_rate,
                "isNotOut": is_not_out,
                "isOnStrike": bool(is_current and not completed and match.striker == name),
            }
        )

    # Bowling rows
    bowler_order: List[str] = list(bowling_squad)
    for b in innings_balls:
        if b.bowler and b.bowler not in bowler_order:
            bowler_order.append(b.bowler)
    bowlers_seen = {b.bowler for b in innings_balls if b.bowler}
    bowling_rows = []
    for name in bowler_order:
        if name not in bowlers_seen:
            continue
        b_balls = [b for b in innings_balls if b.bowler == name]
        b_legal = sum(1 for b in b_balls if b.is_legal)
        conceded = sum(
            b.runs + b.extras
            for b in b_balls
            if b.extra_type not in ("bye", "leg_bye")
        )
        b_wickets = sum(1 for b in b_balls if b.is_wicket)
        # Maidens: overs with 6 legal balls and zero conceded
        over_totals: Dict[int, dict] = {}
        for b in b_balls:
            if not b.is_legal:
                continue
            rec = over_totals.setdefault(b.over_number, {"balls": 0, "runs": 0})
            rec["balls"] += 1
            rec["runs"] += b.runs + b.extras if b.extra_type not in ("bye", "leg_bye") else b.runs
        maidens = sum(
            1 for rec in over_totals.values() if rec["balls"] >= 6 and rec["runs"] == 0
        )
        economy = round(conceded / (b_legal / 6), 2) if b_legal > 0 else None
        bowling_rows.append(
            {
                "name": name,
                "overs": overs_string(b_legal),
                "maidens": maidens,
                "runs": conceded,
                "wickets": b_wickets,
                "economy": economy,
            }
        )

    fow = []
    wicket_no = 0
    for b in innings_balls:
        if b.is_wicket:
            wicket_no += 1
            fow.append(
                {
                    "wicketNumber": wicket_no,
                    "score": f"{b.total_runs}/{b.total_wickets}",
                    "over": f"{b.over_number}.{b.ball_number}",
                    "batter": b.dismissed_batter or b.batter,
                }
            )

    payload = {
        "number": innings_number,
        "team": team_name,
        "shortName": team_short,
        "runs": runs,
        "wickets": wickets,
        "overs": overs_string(legal_balls),
        "runRate": round(runs / (legal_balls / 6), 2) if legal_balls > 0 else 0.0,
        "target": match.target if innings_number == 2 else None,
        "extras": extras_breakdown,
        "batting": batting_rows,
        "bowling": bowling_rows,
        "fallOfWickets": fow,
    }
    if summary and summary.status == "completed" and summary.highlights:
        payload["highlights"] = list(summary.highlights)
    return payload


def serialize_match(db: Session, match: Match) -> dict:
    balls = (
        db.query(Ball)
        .filter(Ball.match_id == match.id)
        .order_by(Ball.seq.asc())
        .all()
    )
    by_innings: Dict[int, List[Ball]] = {}
    for b in balls:
        by_innings.setdefault(b.innings, []).append(b)

    summaries = {
        s.innings: s
        for s in db.query(InningsSummary).filter(InningsSummary.match_id == match.id).all()
    }

    completed = match.status == "completed"
    max_innings = 2 if (2 in by_innings or match.current_innings >= 2 or completed) else 1
    innings_numbers = sorted(set(by_innings.keys()) | set(range(1, max_innings + 1)))
    innings_payloads = []
    for inn_no in innings_numbers:
        is_current = inn_no == match.current_innings and not completed
        innings_payloads.append(
            _build_innings_payload(
                match,
                inn_no,
                by_innings.get(inn_no, []),
                summaries.get(inn_no),
                is_current,
                completed,
            )
        )

    current_no = match.current_innings
    current_payload = next(
        (p for p in innings_payloads if p["number"] == current_no),
        innings_payloads[-1] if innings_payloads else None,
    )
    current_runs = current_payload["runs"] if current_payload else 0
    current_wickets = current_payload["wickets"] if current_payload else 0
    current_overs = current_payload["overs"] if current_payload else "0.0"
    current_legal = sum(1 for b in by_innings.get(current_no, []) if b.is_legal)

    batting_side = _innings_team_side(match, current_no)
    batting_team = _team_name_for_side(match, batting_side)
    bowling_team = _team_name_for_side(match, "B" if batting_side == "A" else "A")
    run_rate = round(current_runs / (current_legal / 6), 2) if current_legal > 0 else 0.0

    target = match.target if current_no == 2 else None
    runs_needed = None
    balls_remaining = None
    required_run_rate = None
    if target is not None and current_no == 2 and not completed:
        runs_needed = max(0, target - current_runs)
        balls_remaining = max(0, match.max_overs * 6 - current_legal)
        required_run_rate = (
            round(runs_needed / (balls_remaining / 6), 2) if balls_remaining > 0 else None
        )

    def batter_card(name: Optional[str]):
        if not name:
            return None
        row = None
        if current_payload:
            row = next((r for r in current_payload["batting"] if r["name"] == name), None)
        return {
            "name": name,
            "runs": row["runs"] if row else 0,
            "balls": row["balls"] if row else 0,
            "fours": row["fours"] if row else 0,
            "sixes": row["sixes"] if row else 0,
        }

    def bowler_card(name: Optional[str]):
        if not name:
            return None
        row = None
        if current_payload:
            row = next((r for r in current_payload["bowling"] if r["name"] == name), None)
        return {
            "name": name,
            "overs": row["overs"] if row else "0.0",
            "maidens": row["maidens"] if row else 0,
            "runs": row["runs"] if row else 0,
            "wickets": row["wickets"] if row else 0,
            "economy": row["economy"] if row else None,
        }

    current_bowler = None
    if not completed:
        bowling_side = "B" if batting_side == "A" else "A"
        bowling_squad = _squad_for_side(match, bowling_side)
        if bowling_squad:
            over_idx = current_legal // 6
            current_bowler = bowling_squad[over_idx % len(bowling_squad)]

    status_text = match.status_text or match.result
    if not status_text:
        if completed:
            status_text = match.result or "Match completed"
        elif match.status == "paused":
            status_text = "Simulation paused"
        else:
            status_text = "Live"

    return {
        "id": match.id,
        "title": match.title,
        "series": match.series,
        "format": match.format,
        "venue": match.venue,
        "startTime": iso(match.start_time),
        "status": match.status,
        "statusText": status_text,
        "teamA": {"name": match.team_a_name, "shortName": match.team_a_short},
        "teamB": {"name": match.team_b_name, "shortName": match.team_b_short},
        "innings": innings_payloads,
        "currentInnings": current_no if not completed else (2 if 2 in by_innings else 1),
        "battingTeam": batting_team,
        "bowlingTeam": bowling_team,
        "scoreText": f"{current_runs}/{current_wickets}" if current_payload else "0/0",
        "runs": current_runs,
        "wickets": current_wickets,
        "overs": current_overs,
        "runRate": run_rate,
        "requiredRunRate": required_run_rate,
        "target": target,
        "ballsRemaining": balls_remaining,
        "runsNeeded": runs_needed,
        "toss": match.toss,
        "result": match.result,
        "lastSeq": int(match.last_seq or 0),
        "updatedAt": iso(match.updated_at),
        "striker": batter_card(match.striker) if not completed else None,
        "nonStriker": batter_card(match.non_striker) if not completed else None,
        "bowler": bowler_card(current_bowler) if not completed else None,
        "simulatorState": match.simulator_state,
    }


def serialize_prediction(pred: Prediction) -> dict:
    return {
        "id": pred.id,
        "userId": pred.user_id,
        "matchId": pred.match_id,
        "innings": pred.innings,
        "over": pred.over_number,
        "bucket": pred.bucket,
        "status": pred.status,
        "actualRuns": pred.actual_runs,
        "pointsEarned": pred.points_earned,
        "isCorrect": pred.is_correct,
        "submittedAt": iso(pred.created_at),
        "lockedAt": iso(pred.locked_at),
        "scoredAt": iso(pred.scored_at),
    }


def serialize_chat(msg, user: User) -> dict:
    return {
        "id": msg.id,
        "matchId": msg.match_id,
        "userId": user.id,
        "username": user.name,
        "message": msg.text,
        "text": msg.text,
        "timestamp": iso(msg.created_at),
        "status": "sent",
    }


def leaderboard_entries(db: Session, match_id: str) -> List[dict]:
    rows = (
        db.query(Prediction, User)
        .join(User, User.id == Prediction.user_id)
        .filter(Prediction.match_id == match_id)
        .all()
    )
    agg: Dict[str, dict] = {}
    for pred, user in rows:
        rec = agg.setdefault(
            user.id,
            {
                "userId": user.id,
                "username": user.name,
                "points": 0,
                "correctPredictions": 0,
                "totalPredictions": 0,
            },
        )
        rec["totalPredictions"] += 1
        if pred.points_earned is not None:
            rec["points"] += int(pred.points_earned)
            if pred.is_correct:
                rec["correctPredictions"] += 1
    entries = sorted(
        agg.values(),
        key=lambda r: (-r["points"], -r["correctPredictions"], r["username"].lower()),
    )
    for idx, entry in enumerate(entries, start=1):
        entry["rank"] = idx
    return entries

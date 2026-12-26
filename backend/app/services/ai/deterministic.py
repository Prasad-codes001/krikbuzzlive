from __future__ import annotations

from typing import Dict, List, Optional, Tuple


def _normalize_question(question: str) -> str:
    cleaned = "".join(ch.lower() if (ch.isalnum() or ch.isspace()) else " " for ch in question)
    return " ".join(cleaned.split())


def _has_any(text: str, phrases: Tuple[str, ...]) -> bool:
    return any(phrase in text for phrase in phrases)


def _fmt_num(value) -> str:
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def _current_innings(facts: dict) -> Optional[dict]:
    current_no = facts.get("current", {}).get("innings")
    for inn in facts.get("innings", []):
        if inn.get("number") == current_no:
            return inn
    innings = facts.get("innings", [])
    return innings[-1] if innings else None


def _top_scorer(facts: dict) -> Optional[dict]:
    candidates = []
    for inn in facts.get("innings", []):
        for row in inn.get("topScorers", []):
            if int(row.get("runs") or 0) > 0 or int(row.get("balls") or 0) > 0:
                candidates.append({**row, "team": inn.get("team")})
    if not candidates:
        return None
    return sorted(candidates, key=lambda r: (-int(r.get("runs") or 0), int(r.get("balls") or 0)))[0]


def _top_bowler(facts: dict) -> Optional[dict]:
    candidates = []
    for inn in facts.get("innings", []):
        for row in inn.get("topBowlers", []):
            if int(row.get("wickets") or 0) > 0:
                candidates.append({**row, "team": inn.get("team")})
    if not candidates:
        return None
    return sorted(
        candidates,
        key=lambda r: (
            -int(r.get("wickets") or 0),
            float(r.get("economy") if r.get("economy") is not None else 999),
        ),
    )[0]


def _format_top_scorer(facts: dict) -> str:
    top = _top_scorer(facts)
    if not top:
        return "No batter has scored runs yet in the stored match data."
    return (
        f"{top['name']} ({top.get('team', 'batting side')}) is the top scorer with "
        f"{top['runs']} runs from {top['balls']} balls "
        f"({top.get('fours', 0)} fours, {top.get('sixes', 0)} sixes)."
    )


def _format_top_bowler(facts: dict) -> str:
    top = _top_bowler(facts)
    if not top:
        return "No bowler has taken a wicket yet in the stored match data."
    econ = top.get("economy")
    econ_text = f", economy {econ}" if econ is not None else ""
    return (
        f"{top['name']} leads the bowling with {top['wickets']} wicket(s) "
        f"from {top['overs']} overs, conceding {top['runs']} runs{econ_text}."
    )


def _format_player(facts: dict, player: str, batting_rows: List[dict], bowling_rows: List[dict]) -> Optional[str]:
    target = player.lower()
    bat = [r for r in batting_rows if r.get("name", "").lower() == target]
    bowl = [r for r in bowling_rows if r.get("name", "").lower() == target]
    if not bat and not bowl:
        return None
    parts: List[str] = []
    if bat:
        runs = sum(int(r.get("runs") or 0) for r in bat)
        balls = sum(int(r.get("balls") or 0) for r in bat)
        fours = sum(int(r.get("fours") or 0) for r in bat)
        sixes = sum(int(r.get("sixes") or 0) for r in bat)
        latest = bat[-1]
        dismissal = str(latest.get("dismissal") or "").strip()
        if latest.get("isNotOut") or dismissal.lower() == "not out":
            status = "not out" if not latest.get("isOnStrike") else "currently on strike"
        else:
            status = dismissal or "dismissed"
        parts.append(
            f"{player} has {runs} run(s) from {balls} ball(s), with {fours} four(s) and "
            f"{sixes} six(es) ({status})."
        )
    if bowl:
        wickets = sum(int(r.get("wickets") or 0) for r in bowl)
        runs = sum(int(r.get("runs") or 0) for r in bowl)
        latest = bowl[-1]
        parts.append(
            f"With the ball, {player} has {wickets} wicket(s) for {runs} run(s) "
            f"in {latest.get('overs', '0.0')} overs."
        )
    return " ".join(parts)


def _format_last_ball(facts: dict) -> str:
    recent = facts.get("recentBalls") or []
    if not recent:
        return "No deliveries have been bowled yet in this match."
    b = recent[-1]
    outcome = []
    if b.get("extraType"):
        outcome.append(f"{b['extras']} {b['extraType']} extra(s)")
    if b.get("isWicket"):
        wicket = b.get("wicketType") or "wicket"
        dismissed = b.get("dismissedBatter")
        outcome.append(f"WICKET ({wicket}{', ' + dismissed if dismissed else ''})")
    if not outcome:
        outcome.append(f"{b.get('runs', 0)} run(s) off the bat")
    return (
        f"Last delivery ({b.get('over', '?')}): {b.get('bowler', 'bowler')} to "
        f"{b.get('batter', 'batter')} — {', '.join(outcome)}. Score after ball: "
        f"{b.get('score', 'not recorded')} (seq {b.get('seq')})."
    )


def _format_summary(facts: dict) -> str:
    current = facts.get("current", {})
    match = facts.get("match", {})
    batting = current.get("battingTeam") or match.get("teams", {}).get("teamA")
    bowling = current.get("bowlingTeam") or match.get("teams", {}).get("teamB")
    inn = current.get("innings")
    pieces = [
        f"{batting} are {current.get('score', '0/0')} after {current.get('overs', '0.0')} overs "
        f"(run rate {_fmt_num(current.get('runRate', 0.0))}) in innings {inn} against {bowling}."
    ]
    if current.get("target") is not None:
        pieces.append(
            f"Target {current['target']}; they need {current.get('runsNeeded')} run(s) from "
            f"{current.get('ballsRemaining')} ball(s) "
            f"(required run rate {_fmt_num(current.get('requiredRunRate'))})."
        )
    top = _top_scorer(facts)
    if top:
        pieces.append(f"Top scorer: {top['name']} with {top['runs']} run(s).")
    bowler = _top_bowler(facts)
    if bowler:
        pieces.append(f"Leading wicket-taker: {bowler['name']} with {bowler['wickets']} wicket(s).")
    return " ".join(pieces)


def _aggregate_player_names(innings: List[dict]) -> Tuple[List[dict], List[dict]]:
    batting, bowling = [], []
    for inn in innings:
        batting.extend(inn.get("batting", []) or [])
        bowling.extend(inn.get("bowling", []) or [])
    return batting, bowling


def answer_from_facts(facts: dict, question: str) -> Tuple[Optional[str], List[str]]:
    """Return a deterministic, database-grounded answer or None if unsupported."""
    q = _normalize_question(question)
    if not q:
        return None
    current = facts.get("current", {}) or {}
    match = facts.get("match", {}) or {}
    teams = match.get("teams", {}) or {}
    innings = facts.get("innings", []) or []
    inn = _current_innings(facts)
    sources = ["stored match scorecard"]

    batting_rows, bowling_rows = _aggregate_player_names(innings)
    player_names = {
        row.get("name")
        for row in batting_rows + bowling_rows
        if isinstance(row.get("name"), str) and row.get("name").strip()
    }
    for name in sorted(player_names, key=len, reverse=True):
        if name.lower() in q:
            answer = _format_player(facts, name, batting_rows, bowling_rows)
            if answer:
                return answer, ["stored match scorecard", "stored ball history"]

    if _has_any(q, ("top scorer", "highest scorer", "leading run scorer", "leading scorer", "most runs", "best batter", "best batsman")):
        return _format_top_scorer(facts), ["stored match scorecard"]

    if _has_any(q, ("top wicket taker", "top wicket", "most wickets", "leading wicket", "best bowler", "best bowling", "wicket taker")):
        return _format_top_bowler(facts), ["stored match scorecard"]

    chasing_phrases = (
        "target",
        "runs needed",
        "runs need",
        "need to win",
        "runs to win",
        "how many runs do they need",
        "how many runs are needed",
        "required run rate",
        "balls remaining",
        "balls left",
        "chase",
    )
    if _has_any(q, chasing_phrases):
        target = current.get("target")
        if target is None:
            return "A target has not been set because the second innings has not started.", ["stored match scorecard"]
        if match.get("status") == "completed" or current.get("runsNeeded") is None:
            result = match.get("result") or match.get("statusText") or "match completed"
            return f"The target was {target}. Match result: {result}.", ["stored match scorecard"]
        if int(current.get("runsNeeded") or 0) <= 0:
            return f"{current.get('battingTeam')} have reached the target of {target}.", ["stored match scorecard"]
        return (
            f"{current.get('battingTeam')} need {current.get('runsNeeded')} run(s) from "
            f"{current.get('ballsRemaining')} ball(s) to reach the target of {target} "
            f"(required run rate {_fmt_num(current.get('requiredRunRate'))})."
        ), ["stored match scorecard"]

    if "run rate" in q:
        return (
            f"The current run rate is {_fmt_num(current.get('runRate', 0.0))} "
            f"after {current.get('overs', '0.0')} overs."
        ), ["stored match scorecard", "stored ball history"]

    if _has_any(q, ("how many wickets", "wickets have fallen", "wickets fallen", "wickets down", "wicket count", "many wickets")):
        return (
            f"{current.get('battingTeam')} have lost {current.get('wickets', 0)} wicket(s) "
            f"and are {current.get('score', '0/0')} after {current.get('overs', '0.0')} overs."
        ), ["stored match scorecard"]

    if _has_any(q, ("how many sixes", "sixes hit", "sixes have", "total sixes")):
        sixes = sum(int(r.get("sixes") or 0) for r in (inn or {}).get("batting", []))
        return f"{current.get('battingTeam')} have hit {sixes} six(es) in this innings.", ["stored match scorecard"]
    if _has_any(q, ("how many fours", "fours hit", "fours have", "total fours")):
        fours = sum(int(r.get("fours") or 0) for r in (inn or {}).get("batting", []))
        return f"{current.get('battingTeam')} have hit {fours} four(s) in this innings.", ["stored match scorecard"]
    if _has_any(q, ("how many extras", "extras have", "total extras", "extras conceded")):
        extras = (inn or {}).get("extras") or {}
        total = extras.get("total", 0)
        parts = [f"{current.get('battingTeam')} have {total} extra(s)"]
        breakdown = []
        for key, label in (("wides", "wides"), ("noBalls", "no-balls"), ("byes", "byes"), ("legByes", "leg-byes")):
            if extras.get(key):
                breakdown.append(f"{extras[key]} {label}")
        if breakdown:
            parts.append(f"({', '.join(breakdown)})")
        return " ".join(parts) + ".", ["stored match scorecard"]

    if _has_any(q, ("how many overs", "overs have been bowled", "overs bowled", "how many balls have been bowled", "how many legal balls", "balls have been bowled")):
        overs = str(current.get("overs", "0.0"))
        try:
            whole, part = overs.split(".")
            legal = int(whole) * 6 + int(part)
        except (ValueError, AttributeError):
            legal = 0
        return f"{legal} legal ball(s) have been bowled ({overs} overs).", ["stored ball history", "stored match scorecard"]

    if _has_any(q, ("current score", "what is the score", "what s the score", "score now", "match score", "scorecard", "how many runs have", "how many runs has", "runs scored")) or "score" in q.split():
        return (
            f"{current.get('battingTeam')} are {current.get('score', '0/0')} after "
            f"{current.get('overs', '0.0')} overs in innings {current.get('innings')} "
            f"(run rate {_fmt_num(current.get('runRate', 0.0))})."
        ), ["stored match scorecard", "stored ball history"]

    if _has_any(q, ("venue", "where is the match", "where is this match", "where is it being played", "stadium", "ground")):
        venue = match.get("venue")
        if not venue:
            return "The venue is not recorded in the stored match data.", ["stored match scorecard"]
        return f"The match venue is {venue}.", ["stored match scorecard"]

    if "toss" in q:
        toss = match.get("toss")
        if not toss:
            return "The toss result is not recorded in the stored match data.", ["stored match scorecard"]
        return f"Toss: {toss}.", ["stored match scorecard"]

    if _has_any(q, ("who won", "who wins", "winner", "match result", "what is the result", "what was the result")):
        result = match.get("result")
        if result:
            return f"Match result: {result}.", ["stored match scorecard"]
        if match.get("status") == "completed":
            return f"The match is completed: {match.get('statusText') or 'result not recorded'}.", ["stored match scorecard"]
        return "The match is not finished yet, so no winner or result has been recorded.", ["stored match scorecard"]

    if _has_any(q, ("who is batting", "batting team", "who is at the crease", "at the crease", "non striker", "nonstriker", "who is on strike", "striker")):
        striker = current.get("striker")
        non_striker = current.get("nonStriker")
        bits = [f"{current.get('battingTeam')} are batting."]
        if striker and striker.get("name"):
            bits.append(f"{striker['name']} is on strike ({striker.get('runs', 0)} runs from {striker.get('balls', 0)} balls).")
        if non_striker and non_striker.get("name"):
            bits.append(f"{non_striker['name']} is at the non-striker's end ({non_striker.get('runs', 0)} runs from {non_striker.get('balls', 0)} balls).")
        return " ".join(bits), ["stored match scorecard"]

    if _has_any(q, ("who is bowling", "bowling team", "current bowler", "who is the bowler", "bowler")):
        bowler = current.get("bowler")
        bits = [f"{current.get('bowlingTeam')} are bowling."]
        if bowler and bowler.get("name"):
            bits.append(
                f"{bowler['name']} is the current bowler ({bowler.get('overs', '0.0')} overs, "
                f"{bowler.get('runs', 0)} runs, {bowler.get('wickets', 0)} wicket(s))."
            )
        return " ".join(bits), ["stored match scorecard"]

    if _has_any(q, ("who is playing", "which teams", "teams playing", "match between", "who are the teams")):
        return (
            f"{teams.get('teamA')} are playing {teams.get('teamB')} in {match.get('title', 'this match')}."
        ), ["stored match scorecard"]

    if _has_any(q, ("format", "type of match", "what series", "which series", "series")):
        bits = []
        if match.get("format"):
            bits.append(f"format {match['format']}")
        if match.get("series"):
            bits.append(f"series {match['series']}")
        if not bits:
            return "The match format and series are not recorded in the stored match data.", ["stored match scorecard"]
        return "This match is " + " and ".join(bits) + ".", ["stored match scorecard"]

    if _has_any(q, ("fall of wickets", "fow", "when did wickets fall", "wicket details")):
        fow = (inn or {}).get("fallOfWickets") or []
        if not fow:
            return "No wickets have fallen yet in the stored match data.", ["stored match scorecard"]
        entries = [
            f"{w.get('wicketNumber')}: {w.get('score')} ({w.get('over')}, {w.get('batter')})"
            for w in fow
        ]
        return "Fall of wickets: " + "; ".join(entries) + ".", ["stored match scorecard"]

    if _has_any(q, ("last ball", "recent ball", "last delivery", "previous ball", "last wicket")):
        return _format_last_ball(facts), ["stored ball history"]

    if _has_any(q, ("summarize", "summary", "situation", "overview", "match update")):
        return _format_summary(facts), ["stored match scorecard", "stored ball history"]

    if _has_any(q, ("match status", "what is the status", "is the match live", "is it live", "match state", "is the match finished", "is the match completed")):
        status_text = match.get("statusText") or ""
        answer = f"Match status: {match.get('status', 'unknown')}"
        if status_text:
            answer += f" ({status_text})"
        if match.get("result"):
            answer += f". Result: {match['result']}"
        return answer + ".", ["stored match scorecard"]

    return None, []


def build_deterministic_response(
    facts: dict,
    question: str,
    *,
    fallback_reason: str,
) -> dict:
    answer, sources = answer_from_facts(facts, question)
    if answer is not None:
        return {
            "answer": answer,
            "refused": False,
            "sources": sources,
            "mode": "deterministic_fact",
            "answerSource": "deterministic",
            "generatedBy": "database_rules",
            "isLLM": False,
            "provider": "database",
            "model": None,
            "fallbackReason": fallback_reason,
            "notice": "Factual answer computed directly from stored match data; not AI-generated analysis.",
        }
    return {
        "answer": (
            "AI analysis is currently unavailable, and this question cannot be answered "
            "from the stored match data. Supported factual questions include current score, "
            "wickets, overs, run rate, target/runs needed, top scorer, top bowler, venue, "
            "toss, recent ball, and match status."
        ),
        "refused": True,
        "sources": [],
        "mode": "deterministic_refusal",
        "answerSource": "deterministic",
        "generatedBy": "database_rules",
        "isLLM": False,
        "provider": "database",
        "model": None,
        "fallbackReason": fallback_reason,
        "notice": "No AI analysis was generated; the request was declined rather than fabricated.",
    }

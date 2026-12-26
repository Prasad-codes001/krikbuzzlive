from __future__ import annotations

import random
from typing import Dict, List, Optional, Tuple

BUCKETS = ("0-5", "6-10", "11+")
BUCKET_ADJACENCY = {
    "0-5": {"0-5", "6-10"},
    "6-10": {"0-5", "6-10", "11+"},
    "11+": {"6-10", "11+"},
}


def bucket_for_runs(runs: int) -> str:
    if runs <= 5:
        return "0-5"
    if runs <= 10:
        return "6-10"
    return "11+"


def score_prediction(predicted_bucket: str, actual_runs: int) -> Tuple[int, bool]:
    """Return (points, is_exact). Exact bucket 10 pts, adjacent 3, else 0."""
    actual_bucket = bucket_for_runs(actual_runs)
    if predicted_bucket == actual_bucket:
        return 10, True
    if actual_bucket in BUCKET_ADJACENCY.get(predicted_bucket, set()):
        return 3, False
    return 0, False


def classify_delivery(
    runs: int,
    extras: int,
    is_wicket: bool,
    extra_type: Optional[str],
) -> Tuple[str, str]:
    """Return (kind, badge) matching the frontend BallEvent contract."""
    if is_wicket:
        return "wicket", "W"
    if extra_type:
        et = extra_type.lower()
        if et.startswith("w"):
            prefix = "Wd"
        elif et.startswith("n"):
            prefix = "Nb"
        elif et.startswith("l"):
            prefix = "Lb"
        elif et.startswith("b"):
            prefix = "B"
        else:
            prefix = "Ex"
        if runs > 0:
            return "extra", f"{runs}{prefix}"
        if extras > 1:
            return "extra", f"{extras}{prefix}"
        return "extra", prefix
    if extras > 0 and runs == 0:
        return "extra", f"{extras}Ex"
    if runs == 6:
        return "six", "6"
    if runs == 4:
        return "four", "4"
    if runs == 0:
        return "dot", "•"
    return "run", str(runs)


def _pick_weighted(rng: random.Random, options: List[Tuple[int, float]]) -> int:
    total = sum(w for _, w in options)
    roll = rng.random() * total
    acc = 0.0
    for value, weight in options:
        acc += weight
        if roll <= acc:
            return value
    return options[-1][0]


def fallback_commentary(draft: dict) -> str:
    bowler = draft.get("bowler") or "Bowler"
    batter = draft.get("batter") or "Batter"
    if draft.get("is_wicket"):
        return f"{bowler} to {batter}, OUT! {draft.get('dismissed_batter') or batter} departs ({draft.get('wicket_type')})."
    extra_type = draft.get("extra_type")
    total = (draft.get("runs") or 0) + (draft.get("extras") or 0)
    if extra_type == "wide":
        return f"{bowler} to {batter}, wide."
    if extra_type == "no_ball":
        return f"{bowler} to {batter}, no ball, {draft.get('runs') or 0} off the bat."
    if extra_type in ("bye", "leg_bye"):
        label = "bye" if extra_type == "bye" else "leg bye"
        return f"{bowler} to {batter}, {draft.get('extras') or 1} {label}{'s' if (draft.get('extras') or 1) != 1 else ''}."
    if draft.get("runs") == 0:
        return f"{bowler} to {batter}, dot ball, no run."
    if draft.get("runs") == 4:
        return f"{bowler} to {batter}, FOUR!"
    if draft.get("runs") == 6:
        return f"{bowler} to {batter}, SIX!"
    return f"{bowler} to {batter}, {draft.get('runs')} run{'s' if (draft.get('runs') or 0) != 1 else ''}."


def simulate_delivery(
    *,
    rng: random.Random,
    innings: int,
    runs: int,
    wickets: int,
    legal_balls: int,
    striker: str,
    non_striker: str,
    next_batter_index: int,
    batting_squad: List[str],
    bowling_squad: List[str],
    max_wickets: int = 10,
) -> Dict:
    """Generate one delivery draft and the resulting strike/batter state.

    Scoring rules implemented:
    - Wides/no-balls are illegal deliveries (do not increment legal-ball count).
    - Byes/leg-byes are legal deliveries.
    - Odd runs exchange strike; over end (6 legal balls) exchanges strike.
    - Wickets replace the striker with the next batter in the batting order.
    """
    over_number = legal_balls // 6
    ball_number = (legal_balls % 6) + 1
    bowler_index = over_number % max(1, len(bowling_squad))
    bowler = bowling_squad[bowler_index]

    runs_off_bat = 0
    extras = 0
    extra_type: Optional[str] = None
    is_legal = True
    is_wicket = False
    wicket_type: Optional[str] = None
    dismissed_batter: Optional[str] = None
    swap_strike = False

    roll = rng.random()
    can_wicket = wickets < max_wickets

    if roll < 0.032:
        # Wide
        extras = 1
        extra_type = "wide"
        is_legal = False
    elif roll < 0.052:
        # No ball with optional runs off the bat
        extras = 1
        extra_type = "no_ball"
        is_legal = False
        runs_off_bat = _pick_weighted(rng, [(0, 55), (1, 25), (4, 12), (6, 8)])
        swap_strike = runs_off_bat % 2 == 1
    elif roll < 0.072:
        # Byes / leg byes
        extra_type = "bye" if rng.random() < 0.5 else "leg_bye"
        extras = _pick_weighted(rng, [(1, 80), (2, 12), (4, 8)])
        swap_strike = extras % 2 == 1
    elif roll < 0.132 and can_wicket:
        is_wicket = True
        wicket_type = rng.choice(["caught", "bowled", "lbw", "run out"])
        dismissed_batter = striker
    else:
        runs_off_bat = _pick_weighted(
            rng,
            [(0, 34), (1, 30), (2, 9), (3, 2), (4, 13), (6, 7), (5, 1)],
        )
        swap_strike = runs_off_bat % 2 == 1

    legal_after = legal_balls + (1 if is_legal else 0)
    runs_after = runs + runs_off_bat + extras
    wickets_after = wickets + (1 if is_wicket else 0)

    striker_after = striker
    non_striker_after = non_striker
    next_index_after = next_batter_index

    if is_wicket:
        if next_batter_index < len(batting_squad):
            striker_after = batting_squad[next_batter_index]
            next_index_after = next_batter_index + 1
        else:
            striker_after = ""

    if swap_strike and striker_after and non_striker_after:
        striker_after, non_striker_after = non_striker_after, striker_after

    over_completed = bool(is_legal and legal_after % 6 == 0)
    if over_completed and striker_after and non_striker_after:
        striker_after, non_striker_after = non_striker_after, striker_after

    draft = {
        "innings": innings,
        "over_number": over_number,
        "ball_number": ball_number,
        "runs": runs_off_bat,
        "extras": extras,
        "extra_type": extra_type,
        "is_legal": is_legal,
        "is_wicket": is_wicket,
        "wicket_type": wicket_type,
        "dismissed_batter": dismissed_batter,
        "batter": striker,
        "non_striker": non_striker,
        "bowler": bowler,
        "runs_after": runs_after,
        "wickets_after": wickets_after,
        "legal_balls_after": legal_after,
        "over_completed": over_completed,
        "striker_after": striker_after or None,
        "non_striker_after": non_striker_after,
        "next_batter_index_after": next_index_after,
    }
    draft["commentary"] = fallback_commentary(draft)
    return draft

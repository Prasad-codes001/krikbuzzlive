from __future__ import annotations

from app.services.ai.deterministic import answer_from_facts, build_deterministic_response


def sample_facts():
    return {
        "match": {
            "title": "Mumbai Mavericks vs Chennai Chargers",
            "format": "T20",
            "series": "Krikbuzz Premier League",
            "venue": "Wankhede Stadium",
            "toss": "Mumbai Mavericks won the toss and elected to bat",
            "status": "live",
            "statusText": "Mumbai Mavericks need 45 runs from 30 balls",
            "result": None,
            "teams": {"teamA": "Mumbai Mavericks", "teamB": "Chennai Chargers"},
        },
        "current": {
            "innings": 2,
            "battingTeam": "Mumbai Mavericks",
            "bowlingTeam": "Chennai Chargers",
            "score": "76/2",
            "overs": "16.4",
            "runRate": 7.2,
            "wickets": 2,
            "target": 121,
            "runsNeeded": 45,
            "ballsRemaining": 30,
            "requiredRunRate": 9.0,
            "striker": {"name": "Rohan Verma", "runs": 54, "balls": 40},
            "nonStriker": {"name": "Arjun Nair", "runs": 12, "balls": 10},
            "bowler": {
                "name": "Karthik Menon",
                "overs": "3.4",
                "runs": 24,
                "wickets": 3,
            },
        },
        "innings": [
            {
                "number": 2,
                "team": "Mumbai Mavericks",
                "extras": {"total": 8, "wides": 5, "noBalls": 1, "byes": 2, "legByes": 0},
                "batting": [
                    {
                        "name": "Rohan Verma",
                        "runs": 54,
                        "balls": 40,
                        "fours": 6,
                        "sixes": 2,
                        "dismissal": "",
                        "isNotOut": True,
                        "isOnStrike": True,
                    },
                    {
                        "name": "Arjun Nair",
                        "runs": 12,
                        "balls": 10,
                        "fours": 1,
                        "sixes": 0,
                        "dismissal": "",
                        "isNotOut": True,
                        "isOnStrike": False,
                    },
                ],
                "bowling": [
                    {
                        "name": "Karthik Menon",
                        "overs": "3.4",
                        "runs": 24,
                        "wickets": 3,
                        "economy": 6.55,
                    }
                ],
                "topScorers": [
                    {"name": "Rohan Verma", "runs": 54, "balls": 40, "fours": 6, "sixes": 2}
                ],
                "topBowlers": [
                    {
                        "name": "Karthik Menon",
                        "overs": "3.4",
                        "runs": 24,
                        "wickets": 3,
                        "economy": 6.55,
                    }
                ],
                "fallOfWickets": [
                    {"wicketNumber": 1, "score": "20/1", "over": "2.3", "batter": "Aarav Shah"},
                    {"wicketNumber": 2, "score": "45/2", "over": "6.1", "batter": "Vikram Rao"},
                ],
            }
        ],
        "recentBalls": [
            {
                "seq": 100,
                "over": "16.4",
                "bowler": "Karthik Menon",
                "batter": "Rohan Verma",
                "runs": 1,
                "extraType": None,
                "extras": 0,
                "isWicket": False,
                "score": "76/2",
            }
        ],
    }


def test_deterministic_score_and_rate_answers():
    facts = sample_facts()

    answer, sources = answer_from_facts(facts, "What is the current score?")
    assert "Mumbai Mavericks are 76/2 after 16.4 overs" in answer
    assert answer == answer_from_facts(facts, "Score?")[0]
    assert sources

    answer, _ = answer_from_facts(facts, "What is the current run rate?")
    assert "7.20" in answer

    answer, _ = answer_from_facts(facts, "What is the required run rate?")
    assert "45 run(s) from 30 ball(s)" in answer
    assert "9.00" in answer

    answer, _ = answer_from_facts(facts, "How many overs have been bowled?")
    assert "100 legal ball(s)" in answer
    assert "16.4 overs" in answer


def test_deterministic_leaders_and_player_stats():
    facts = sample_facts()

    answer, _ = answer_from_facts(facts, "Who is the top scorer?")
    assert "Rohan Verma" in answer
    assert "54 runs" in answer

    answer, _ = answer_from_facts(facts, "Who is the best bowler?")
    assert "Karthik Menon" in answer
    assert "3 wicket(s)" in answer

    answer, sources = answer_from_facts(facts, "How is Rohan Verma batting?")
    assert "Rohan Verma has 54 run(s) from 40 ball(s)" in answer
    assert "currently on strike" in answer
    assert "stored ball history" in sources

    answer, _ = answer_from_facts(facts, "Give me Karthik Menon's bowling stats")
    assert "3 wicket(s) for 24 run(s)" in answer


def test_deterministic_match_context_and_history():
    facts = sample_facts()

    assert "Wankhede Stadium" in answer_from_facts(facts, "What is the venue?")[0]
    assert "Mumbai Mavericks won the toss" in answer_from_facts(facts, "Who won the toss?")[0]
    assert "not finished yet" in answer_from_facts(facts, "Who won the match?")[0]

    answer, _ = answer_from_facts(facts, "Who is at the crease?")
    assert "Rohan Verma is on strike" in answer
    assert "Arjun Nair is at the non-striker's end" in answer

    answer, _ = answer_from_facts(facts, "Who is bowling?")
    assert "Karthik Menon is the current bowler" in answer

    answer, _ = answer_from_facts(facts, "Which teams are playing?")
    assert "Mumbai Mavericks are playing Chennai Chargers" in answer

    answer, _ = answer_from_facts(facts, "What format and series is this?")
    assert "format T20" in answer
    assert "series Krikbuzz Premier League" in answer

    answer, _ = answer_from_facts(facts, "What is the fall of wickets?")
    assert "1: 20/1" in answer
    assert "Vikram Rao" in answer

    answer, _ = answer_from_facts(facts, "What happened on the last ball?")
    assert "Rohan Verma" in answer
    assert "seq 100" in answer

    answer, _ = answer_from_facts(facts, "Summarize the match")
    assert "Mumbai Mavericks are 76/2" in answer
    assert "Target 121" in answer
    assert "Top scorer: Rohan Verma" in answer

    answer, _ = answer_from_facts(facts, "What is the match status?")
    assert "Match status: live" in answer


def test_deterministic_totals_and_unsupported_refusal():
    facts = sample_facts()

    assert "2 six(es)" in answer_from_facts(facts, "How many sixes have been hit?")[0]
    assert "7 four(s)" in answer_from_facts(facts, "How many fours?")[0]
    answer, _ = answer_from_facts(facts, "How many extras?")
    assert "8 extra(s)" in answer
    assert "5 wides" in answer

    assert answer_from_facts(facts, "Will it rain tomorrow?") == (None, [])

    response = build_deterministic_response(
        facts, "Will it rain tomorrow?", fallback_reason="provider_unavailable"
    )
    assert response["refused"] is True
    assert response["mode"] == "deterministic_refusal"
    assert response["isLLM"] is False
    assert response["sources"] == []

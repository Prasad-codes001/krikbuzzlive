from __future__ import annotations

import asyncio
import logging
import random
from datetime import datetime, timezone
from typing import Dict, Optional, Set

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.cricket import simulate_delivery
from app.database import SessionLocal
from app.models import AICommentary, Ball, ChatMessage, InningsSummary, Match, Prediction
from app.serializers import leaderboard_entries, serialize_ball, serialize_match
from app.services.ai.commentary import generate_ball_commentary
from app.services.ai.summary import generate_innings_summary
from app.services.predictions import finalize_predictions_for_ball
from app.services.push import send_wicket_pushes
from app.services.ws_manager import manager

logger = logging.getLogger("krikbuzz.simulator")


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _batting_squad(match: Match, innings: int):
    if innings % 2 == 1:
        return list(match.squad_a or []), list(match.squad_b or []), match.team_a_name
    return list(match.squad_b or []), list(match.squad_a or []), match.team_b_name


def reset_match_state_in_db(db, match: Match) -> None:
    """Reset a match to a fresh two-innings game (used by demo cycle restart)."""
    db.query(Ball).filter(Ball.match_id == match.id).delete(synchronize_session=False)
    db.query(Prediction).filter(Prediction.match_id == match.id).delete(synchronize_session=False)
    db.query(AICommentary).filter(AICommentary.match_id == match.id).delete(synchronize_session=False)
    db.query(InningsSummary).filter(InningsSummary.match_id == match.id).delete(synchronize_session=False)
    squad_a = list(match.squad_a or [])
    now = _now()
    match.start_time = now
    match.current_innings = 1
    match.target = None
    match.striker = squad_a[0] if squad_a else None
    match.non_striker = squad_a[1] if len(squad_a) > 1 else None
    match.next_batter_index = 2
    # Never rewind `last_seq`: WebSocket clients reconnect with their last seen
    # sequence, so sequences must stay monotonic for the lifetime of the match.
    match.status = "live"
    match.result = None
    match.status_text = None
    match.simulator_state = "running"
    match.updated_at = now


class SimulatorService:
    def __init__(self) -> None:
        self._tasks: Dict[str, asyncio.Task] = {}
        self._lock: Optional[asyncio.Lock] = None
        self._match_locks: Dict[str, asyncio.Lock] = {}
        self._background: Set[asyncio.Task] = set()
        self._stopping = False
        self._rng = random.Random()

    def _get_lock(self) -> asyncio.Lock:
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock

    def _match_lock(self, match_id: str) -> asyncio.Lock:
        lock = self._match_locks.get(match_id)
        if lock is None:
            lock = asyncio.Lock()
            self._match_locks[match_id] = lock
        return lock

    def seed_rng(self, seed: int) -> None:
        self._rng.seed(seed)

    def _spawn_background(self, coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._background.add(task)

        def _done(t):
            self._background.discard(t)
            try:
                t.result()
            except Exception:
                pass

        task.add_done_callback(_done)
        return task

    # ------------------------------------------------------------------
    # Persistence / generation
    # ------------------------------------------------------------------
    def _produce_sync(
        self,
        match_id: str,
        *,
        allow_paused: bool = False,
        rng: Optional[random.Random] = None,
    ) -> dict:
        db = SessionLocal()
        try:
            match = (
                db.query(Match)
                .filter(Match.id == match_id)
                .with_for_update()
                .first()
            )
            if not match:
                return {"skipped": True, "reason": "not_found"}
            if match.status == "completed":
                return {"skipped": True, "reason": "completed"}
            if match.status == "paused" and not allow_paused:
                return {"skipped": True, "reason": "paused"}
            if match.status not in ("live", "paused"):
                return {"skipped": True, "reason": f"status:{match.status}"}

            innings = int(match.current_innings or 1)
            ball_rows = (
                db.query(Ball.runs, Ball.extras, Ball.is_wicket, Ball.is_legal)
                .filter(Ball.match_id == match_id, Ball.innings == innings)
                .all()
            )
            runs = sum((r.runs or 0) + (r.extras or 0) for r in ball_rows)
            wickets = sum(1 for r in ball_rows if r.is_wicket)
            legal_balls = sum(1 for r in ball_rows if r.is_legal)

            batting_squad, bowling_squad, _ = _batting_squad(match, innings)
            if not batting_squad or not bowling_squad:
                return {"skipped": True, "reason": "missing_squads"}

            striker = match.striker or batting_squad[0]
            non_striker = match.non_striker or (
                batting_squad[1] if len(batting_squad) > 1 else ""
            )
            next_idx = int(match.next_batter_index or 2)

            use_rng = rng or self._rng
            draft = simulate_delivery(
                rng=use_rng,
                innings=innings,
                runs=runs,
                wickets=wickets,
                legal_balls=legal_balls,
                striker=striker,
                non_striker=non_striker,
                next_batter_index=next_idx,
                batting_squad=batting_squad,
                bowling_squad=bowling_squad,
                max_wickets=int(match.max_wickets or 10),
            )

            max_wickets = int(match.max_wickets or 10)
            max_overs = int(match.max_overs or 20)
            target = match.target
            ended = (
                draft["wickets_after"] >= max_wickets
                or draft["legal_balls_after"] >= max_overs * 6
                or (
                    innings == 2
                    and target is not None
                    and draft["runs_after"] >= target
                )
            )

            over_ball_count_before = (
                db.query(func.count(Ball.id))
                .filter(
                    Ball.match_id == match_id,
                    Ball.innings == innings,
                    Ball.over_number == draft["over_number"],
                )
                .scalar()
                or 0
            )
            started_over = int(over_ball_count_before) == 0

            max_existing_seq = (
                db.query(func.coalesce(func.max(Ball.seq), 0))
                .filter(Ball.match_id == match_id)
                .scalar()
                or 0
            )
            seq = max(int(match.last_seq or 0), int(max_existing_seq)) + 1

            now = _now()
            ball = Ball(
                match_id=match_id,
                innings=innings,
                seq=seq,
                over_number=draft["over_number"],
                ball_number=draft["ball_number"],
                runs=draft["runs"],
                extras=draft["extras"],
                extra_type=draft["extra_type"],
                is_legal=draft["is_legal"],
                is_wicket=draft["is_wicket"],
                wicket_type=draft["wicket_type"],
                dismissed_batter=draft["dismissed_batter"],
                batter=draft["batter"],
                non_striker=draft["non_striker"],
                bowler=draft["bowler"],
                total_runs=draft["runs_after"],
                total_wickets=draft["wickets_after"],
                commentary=draft["commentary"],
                created_at=now,
            )
            db.add(ball)
            db.flush()

            match.last_seq = seq
            match.updated_at = now

            ended_innings: Optional[int] = None
            if ended:
                ended_innings = innings
                if innings == 1:
                    match.current_innings = 2
                    match.target = draft["runs_after"] + 1
                    b_squad, _, _ = _batting_squad(match, 2)
                    match.striker = b_squad[0] if b_squad else None
                    match.non_striker = b_squad[1] if len(b_squad) > 1 else None
                    match.next_batter_index = 2
                else:
                    opp_target = int(match.target or (draft["runs_after"] + 1))
                    batting_team = match.team_b_name if innings % 2 == 0 else match.team_a_name
                    bowling_team = match.team_a_name if innings % 2 == 0 else match.team_b_name
                    if draft["runs_after"] >= opp_target:
                        wickets_left = max(0, max_wickets - draft["wickets_after"])
                        result = (
                            f"{batting_team} won by {wickets_left} "
                            f"wicket{'s' if wickets_left != 1 else ''}"
                        )
                    elif draft["runs_after"] == opp_target - 1:
                        result = "Match tied"
                    else:
                        margin = opp_target - 1 - draft["runs_after"]
                        result = (
                            f"{bowling_team} won by {margin} "
                            f"run{'s' if margin != 1 else ''}"
                        )
                    match.status = "completed"
                    match.simulator_state = "stopped"
                    match.result = result
                    match.status_text = result
                    match.striker = draft["striker_after"]
                    match.non_striker = draft["non_striker_after"]
                    match.next_batter_index = draft["next_batter_index_after"]
            else:
                match.striker = draft["striker_after"]
                match.non_striker = draft["non_striker_after"]
                match.next_batter_index = draft["next_batter_index_after"]

            prediction_effects = finalize_predictions_for_ball(
                db,
                match,
                ball,
                over_completed=bool(draft["over_completed"]),
                innings_ended=bool(ended),
            )

            db.commit()
            db.refresh(ball)
            db.refresh(match)

            ball_payload = serialize_ball(ball)
            match_payload = serialize_match(db, match)

            extra_events = []
            if started_over:
                extra_events.append(
                    {
                        "type": "prediction_lock",
                        "matchId": match_id,
                        "innings": innings,
                        "over": started_over and draft["over_number"] + 1,
                    }
                )
            for rec in prediction_effects["locked"]:
                extra_events.append(
                    {"type": "prediction", "data": rec, "meta": "locked"}
                )
            for rec in prediction_effects["scored"]:
                extra_events.append(
                    {"type": "prediction", "data": rec, "meta": "scored"}
                )
            if prediction_effects["scored"] or prediction_effects["scored_over"]:
                entries = leaderboard_entries(db, match_id)
                extra_events.append({"type": "leaderboard", "data": entries})

            return {
                "skipped": False,
                "seq": seq,
                "innings": innings,
                "ball": ball_payload,
                "match": match_payload,
                "events": extra_events,
                "started_over": started_over,
                "match_completed": bool(ended and innings >= 2),
                "innings_ended": ended,
                "ended_innings": ended_innings,
                "target": match.target,
            }
        except IntegrityError:
            db.rollback()
            logger.warning("Sequence collision while producing ball for %s; retrying", match_id)
            raise
        finally:
            db.close()

    async def produce_ball(
        self,
        match_id: str,
        *,
        allow_paused: bool = False,
        seed: Optional[int] = None,
        from_loop: bool = False,
    ) -> dict:
        async with self._match_lock(match_id):
            return await self._produce_ball_unlocked(
                match_id,
                allow_paused=allow_paused,
                seed=seed,
                from_loop=from_loop,
            )

    async def _produce_ball_unlocked(
        self,
        match_id: str,
        *,
        allow_paused: bool = False,
        seed: Optional[int] = None,
        from_loop: bool = False,
    ) -> dict:
        rng = random.Random(seed) if seed is not None else self._rng
        result = None
        for attempt in range(3):
            try:
                result = await asyncio.to_thread(
                    self._produce_sync,
                    match_id,
                    allow_paused=allow_paused,
                    rng=rng,
                )
                break
            except IntegrityError:
                if attempt == 2:
                    return {"skipped": True, "reason": "sequence_collision"}
                await asyncio.sleep(0.05)
        if result is None or result.get("skipped"):
            return result or {"skipped": True, "reason": "unknown"}

        seq = result["seq"]
        ball_event = {
            "type": "ball",
            "seq": seq,
            "ball": result["ball"],
            "match": result["match"],
        }
        # Persisted before broadcast (commit happened in _produce_sync).
        await manager.publish(match_id, ball_event)
        for event in result.get("events", []):
            await manager.publish(match_id, event)

        if settings.AI_COMMENTARY_ENABLED:
            skip_idle = (
                from_loop
                and settings.AI_COMMENTARY_REQUIRE_VIEWERS
                and manager.connection_count(match_id) == 0
            )
            if not skip_idle:
                self._spawn_background(generate_ball_commentary(match_id, seq))
        if result["ball"].get("isWicket"):
            self._spawn_background(send_wicket_pushes(match_id, result["ball"]))
        if result.get("innings_ended") and result.get("ended_innings"):
            if settings.AI_SUMMARY_ENABLED:
                self._spawn_background(
                    generate_innings_summary(match_id, result["ended_innings"])
                )
        return result

    # ------------------------------------------------------------------
    # Loop + controls
    # ------------------------------------------------------------------
    async def _ensure_loop(self, match_id: str) -> bool:
        async with self._get_lock():
            existing = self._tasks.get(match_id)
            if existing is not None and not existing.done():
                return False
            task = asyncio.create_task(self._run_loop(match_id))
            self._tasks[match_id] = task

            def _cleanup(t, mid=match_id):
                if self._tasks.get(mid) is t:
                    self._tasks.pop(mid, None)

            task.add_done_callback(_cleanup)
            return True

    async def _run_loop(self, match_id: str) -> None:
        interval = min(max(0.05, float(settings.SIMULATOR_INTERVAL_SECONDS)), 3.0)
        while not self._stopping:
            db = SessionLocal()
            try:
                match = db.query(Match.status, Match.simulator_state).filter(Match.id == match_id).first()
                if not match:
                    return
                if match.status != "live" or match.simulator_state != "running":
                    return
            finally:
                db.close()

            await asyncio.sleep(interval)
            if self._stopping:
                return
            try:
                result = await self.produce_ball(match_id, from_loop=True)
            except Exception as exc:
                logger.warning("Simulator loop error for %s: %s: %s", match_id, type(exc).__name__, str(exc)[:300])
                await asyncio.sleep(1.0)
                continue
            if result.get("skipped"):
                reason = result.get("reason")
                if reason == "completed":
                    if (
                        match_id == settings.DEMO_MATCH_ID
                        and settings.SIMULATOR_AUTO_RESTART
                    ):
                        self._spawn_background(self._auto_restart(match_id))
                    return
                if reason in ("paused", "not_found") or str(reason).startswith("status:"):
                    return

    async def _auto_restart(self, match_id: str) -> None:
        await asyncio.sleep(max(0.1, float(settings.SIMULATOR_RESTART_DELAY_SECONDS)))
        if self._stopping:
            return
        try:
            await self.start_fresh(match_id)
        except Exception:
            logger.exception("Auto restart failed for %s", match_id)

    def _start_fresh_sync(self, match_id: str) -> Optional[dict]:
        db = SessionLocal()
        try:
            match = db.query(Match).filter(Match.id == match_id).with_for_update().first()
            if not match:
                return None
            reset_match_state_in_db(db, match)
            db.commit()
            db.refresh(match)
            return serialize_match(db, match)
        finally:
            db.close()

    async def start_fresh(self, match_id: str) -> Optional[dict]:
        async with self._match_lock(match_id):
            return await self._start_fresh_unlocked(match_id)

    async def _start_fresh_unlocked(self, match_id: str) -> Optional[dict]:
        snapshot = await asyncio.to_thread(self._start_fresh_sync, match_id)
        if snapshot is not None:
            await manager.publish(match_id, {"type": "match", "match": snapshot})
            await self._ensure_loop(match_id)
        return snapshot

    async def startup(self) -> None:
        self._stopping = False
        if not settings.SIMULATOR_ENABLED:
            return
        db = SessionLocal()
        try:
            rows = (
                db.query(Match.id)
                .filter(Match.status == "live", Match.simulator_state == "running")
                .all()
            )
            ids = [r[0] for r in rows]
        finally:
            db.close()
        for match_id in ids:
            await self._ensure_loop(match_id)

    async def shutdown(self) -> None:
        self._stopping = True
        for task in list(self._tasks.values()):
            task.cancel()
        for task in list(self._tasks.values()):
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        self._tasks.clear()
        for task in list(self._background):
            task.cancel()
        for task in list(self._background):
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        self._background.clear()

    async def wait_background(self) -> None:
        if self._background:
            await asyncio.gather(*list(self._background), return_exceptions=True)

    def _set_state_sync(self, match_id: str, action: str) -> dict:
        db = SessionLocal()
        try:
            match = db.query(Match).filter(Match.id == match_id).with_for_update().first()
            if not match:
                return {"error": "not_found"}
            now = _now()
            if action == "start":
                if match.status == "completed":
                    reset_match_state_in_db(db, match)
                    action_taken = "restarted"
                else:
                    match.status = "live"
                    match.simulator_state = "running"
                    match.updated_at = now
                    action_taken = "started" if match.status == "live" else "updated"
                db.commit()
                db.refresh(match)
                return {
                    "action_taken": action_taken,
                    "snapshot": serialize_match(db, match),
                    "simulatorState": match.simulator_state,
                    "status": match.status,
                }
            if action == "resume":
                if match.status == "completed":
                    return {"error": "completed"}
                match.status = "live"
                match.simulator_state = "running"
                match.updated_at = now
                db.commit()
                db.refresh(match)
                return {
                    "action_taken": "resumed",
                    "snapshot": serialize_match(db, match),
                    "simulatorState": match.simulator_state,
                    "status": match.status,
                }
            if action == "pause":
                if match.status == "completed":
                    match.simulator_state = "stopped"
                    db.commit()
                    return {
                        "action_taken": "already_completed",
                        "snapshot": serialize_match(db, match),
                        "simulatorState": match.simulator_state,
                        "status": match.status,
                    }
                match.status = "paused"
                match.simulator_state = "paused"
                match.updated_at = now
                db.commit()
                db.refresh(match)
                return {
                    "action_taken": "paused",
                    "snapshot": serialize_match(db, match),
                    "simulatorState": match.simulator_state,
                    "status": match.status,
                }
            if action == "step":
                if match.status == "completed":
                    return {"error": "completed"}
                return {
                    "action_taken": "step_ready",
                    "snapshot": serialize_match(db, match),
                    "simulatorState": match.simulator_state,
                    "status": match.status,
                }
            return {"error": "invalid_action"}
        finally:
            db.close()

    async def control(self, match_id: str, action: str) -> dict:
        async with self._match_lock(match_id):
            return await self._control_unlocked(match_id, action)

    async def _control_unlocked(self, match_id: str, action: str) -> dict:
        state = await asyncio.to_thread(self._set_state_sync, match_id, action)
        if state.get("error") == "not_found":
            return {"ok": False, "status_code": 404, "detail": f"Match '{match_id}' not found"}
        if state.get("error") == "completed":
            return {
                "ok": False,
                "status_code": 409,
                "detail": "Match is completed; use action 'start' to reset and start a new simulation",
            }
        if state.get("error") == "invalid_action":
            return {"ok": False, "status_code": 400, "detail": "Invalid simulator action"}

        if action == "step":
            produced = await self._produce_ball_unlocked(match_id, allow_paused=True)
            if produced.get("skipped"):
                reason = produced.get("reason")
                if reason == "completed":
                    return {
                        "ok": False,
                        "status_code": 409,
                        "detail": "Match is completed; use action 'start' to reset",
                    }
                if reason == "not_found":
                    return {"ok": False, "status_code": 404, "detail": "Match not found"}
                return {"ok": False, "status_code": 409, "detail": f"Cannot step: {reason}"}
            await manager.publish(
                match_id, {"type": "match", "match": produced["match"]}
            )
            return {
                "ok": True,
                "status_code": 200,
                "action": action,
                "action_taken": "stepped",
                "message": f"Simulated delivery seq #{produced['seq']} for {match_id}",
                "match": produced["match"],
                "seq": produced["seq"],
                "ball": produced["ball"],
                "simulatorState": "paused" if produced["match"].get("status") == "paused" else "running",
                "status": produced["match"].get("status"),
            }

        if action in ("start", "resume"):
            started = await self._ensure_loop(match_id)
            snapshot = state["snapshot"]
            await manager.publish(match_id, {"type": "match", "match": snapshot})
            msg = {
                "started": "Simulator started",
                "restarted": "Match reset and simulator started",
                "resumed": "Simulator resumed",
            }.get(state["action_taken"], "Simulator running")
            if not started:
                msg += " (loop already running)"
            return {
                "ok": True,
                "status_code": 200,
                "action": action,
                "action_taken": state["action_taken"],
                "message": msg,
                "match": snapshot,
                "simulatorState": "running",
                "status": snapshot.get("status"),
            }

        if action == "pause":
            snapshot = state["snapshot"]
            await manager.publish(match_id, {"type": "match", "match": snapshot})
            return {
                "ok": True,
                "status_code": 200,
                "action": action,
                "action_taken": state["action_taken"],
                "message": "Simulator paused" if state["action_taken"] == "paused" else "Match already completed",
                "match": snapshot,
                "simulatorState": state["simulatorState"],
                "status": snapshot.get("status"),
            }
        return {"ok": False, "status_code": 400, "detail": "Invalid simulator action"}

    def active_loops(self) -> int:
        return sum(1 for t in self._tasks.values() if not t.done())


simulator = SimulatorService()

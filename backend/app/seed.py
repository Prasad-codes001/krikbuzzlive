from __future__ import annotations

import logging
from datetime import datetime, timezone

from app.config import settings
from app.database import SessionLocal
from app.models import Match, User
from app.security import hash_password
from app.services.simulator import reset_match_state_in_db

logger = logging.getLogger("krikbuzz.seed")

SQUAD_A = [
    "Rohan Verma",
    "Aarav Mehta",
    "Kabir Singh",
    "Dev Patel",
    "Ishaan Rao",
    "Vikram Nair",
    "Arjun Kulkarni",
    "Manav Joshi",
    "Rahul Chahar",
    "Siddharth Iyer",
    "Yash Thakur",
]

SQUAD_B = [
    "Karthik Menon",
    "Nikhil Sharma",
    "Aditya Pillai",
    "Rajat Khanna",
    "Varun Deshpande",
    "Suryansh Yadav",
    "Harish Reddy",
    "Pranav Bhatia",
    "Deepak Choudhary",
    "Amit Mishra",
    "Sanjay Kumar",
]


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _ensure_admin_account(
    db, *, email: str, password: str, name: str, label: str
) -> bool:
    normalized = email.strip().lower()
    existing = db.query(User).filter(User.email == normalized).first()
    if existing:
        logger.info(
            "%s account already exists (%s); leaving role and password unchanged",
            label,
            normalized,
        )
        return False
    db.add(
        User(
            name=name,
            email=normalized,
            password_hash=hash_password(password),
            role="admin",
        )
    )
    logger.info("Provisioned %s account (%s)", label, normalized)
    return True


def ensure_seed_data() -> None:
    settings.validate_runtime()
    db = SessionLocal()
    try:
        accounts_changed = False
        if settings.admin_emails:
            for email in settings.admin_emails:
                if _ensure_admin_account(
                    db,
                    email=email,
                    password=settings.ADMIN_PASSWORD,
                    name="Krikbuzz Admin",
                    label="Bootstrap admin",
                ):
                    accounts_changed = True

        if settings.DEMO_ADMIN_ENABLED:
            if settings.is_production:
                raise RuntimeError("Demo admin provisioning is not allowed in production.")
            if _ensure_admin_account(
                db,
                email=settings.DEMO_ADMIN_EMAIL,
                password=settings.DEMO_ADMIN_PASSWORD,
                name="Demo Admin",
                label="Demo admin",
            ):
                accounts_changed = True

        if accounts_changed:
            db.commit()

        demo_id = settings.DEMO_MATCH_ID or "demo"
        match = db.query(Match).filter(Match.id == demo_id).first()
        if not match:
            match = Match(
                id=demo_id,
                title="Mumbai Mavericks vs Chennai Chargers",
                series="Krikbuzz Live T20",
                format="T20",
                venue="Wankhede Stadium, Mumbai",
                start_time=_now(),
                toss="Mumbai Mavericks won the toss and elected to bat",
                status="live",
                status_text="Live",
                team_a_name="Mumbai Mavericks",
                team_a_short="MM",
                team_b_name="Chennai Chargers",
                team_b_short="CC",
                squad_a=list(SQUAD_A),
                squad_b=list(SQUAD_B),
                max_overs=20,
                max_wickets=10,
                current_innings=1,
                target=None,
                striker=SQUAD_A[0],
                non_striker=SQUAD_A[1],
                next_batter_index=2,
                last_seq=0,
                simulator_state="running",
            )
            db.add(match)
            db.commit()
        else:
            changed = False
            if not match.squad_a:
                match.squad_a = list(SQUAD_A)
                changed = True
            if not match.squad_b:
                match.squad_b = list(SQUAD_B)
                changed = True
            if match.status == "completed" and settings.SIMULATOR_AUTO_RESTART:
                reset_match_state_in_db(db, match)
                changed = True
            elif match.status == "live" and match.simulator_state not in ("running", "paused"):
                match.simulator_state = "running"
                changed = True
            if changed:
                db.commit()
    finally:
        db.close()

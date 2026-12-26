from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.models import User
from app.schemas import SimulateRequest
from app.security import require_admin
from app.services.simulator import simulator

router = APIRouter(prefix="/api/matches", tags=["simulator"])


@router.post("/{match_id}/simulate")
async def control_simulator(
    match_id: str,
    payload: SimulateRequest,
    admin: User = Depends(require_admin),
):
    result = await simulator.control(match_id, payload.action)
    if not result.get("ok"):
        raise HTTPException(
            status_code=int(result.get("status_code", 400)),
            detail=result.get("detail", "Simulator action failed"),
        )
    payload_out = {k: v for k, v in result.items() if k != "ok"}
    payload_out["ok"] = True
    payload_out["triggeredBy"] = {"id": admin.id, "name": admin.name, "role": admin.role}
    return payload_out

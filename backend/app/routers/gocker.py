"""Gocker integration routes."""

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request

from app.auth import get_current_user, require_step_up
from app.config import get_settings
from app.db import db
from app.services import gocker_service

router = APIRouter(prefix="/api/gocker", tags=["gocker"])


@router.get("/overview")
async def gocker_overview(
    refresh: bool = Query(default=False),
    _: str = Depends(get_current_user),
) -> dict[str, Any]:
    return await gocker_service.get_gocker_overview(force_refresh=refresh)


@router.post("/apps/{app_id}/{action}")
async def gocker_app_action(
    app_id: str,
    action: str,
    request: Request,
    x_mi9_stepup: str | None = Header(default=None, alias="X-MI9-StepUp-Token"),
    user: str = Depends(get_current_user),
) -> dict[str, Any]:
    if action in {"stop", "restart"}:
        checker = require_step_up("gocker_control", lambda r: r.path_params.get("app_id", "*"))
        checker(request, x_mi9_stepup, user, get_settings())
    try:
        res = await gocker_service.gocker_app_action(app_id, action)
        db.record_audit(user, "admin", f"gocker_{action}", app_id, "ok", request.client.host if request.client else "")
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

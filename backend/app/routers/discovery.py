"""Unified service discovery, health probing, logs, and safe control routes."""

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request

from app.auth import get_current_user, require_step_up
from app.config import get_settings
from app.db import db
from app.services import discovery_service

router = APIRouter(prefix="/api/services", tags=["discovery"])


@router.get("/inventory")
async def get_inventory(
    refresh: bool = Query(default=False),
    category: str = Query(default=""),
    state: str = Query(default=""),
    q: str = Query(default=""),
    _: str = Depends(get_current_user),
) -> dict[str, Any]:
    data = await discovery_service.get_inventory(force_refresh=refresh)
    services = data.get("services", [])
    if category:
        services = [s for s in services if s.get("category") == category]
    if state:
        services = [s for s in services if s.get("state") == state]
    if q.strip():
        needle = q.strip().lower()
        services = [
            s
            for s in services
            if needle in s.get("name", "").lower()
            or needle in s.get("display_name", "").lower()
            or needle in s.get("description", "").lower()
            or needle in s.get("health_reason", "").lower()
        ]
    return {**data, "services": services}


@router.get("/inventory/{service_id:path}/logs")
async def get_inventory_logs(
    service_id: str,
    lines: int = Query(default=120, ge=10, le=500),
    _: str = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return await discovery_service.get_service_logs(service_id, lines=lines)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/inventory/{service_id:path}/{action}")
async def control_inventory_service(
    service_id: str,
    action: str,
    request: Request,
    x_mi9_stepup: str | None = Header(default=None, alias="X-MI9-StepUp-Token"),
    user: str = Depends(get_current_user),
) -> dict[str, Any]:
    if action in {"stop", "restart"}:
        checker = require_step_up("service_control", lambda r: r.path_params.get("service_id", "*"))
        checker(request, x_mi9_stepup, user, get_settings())
    try:
        res = await discovery_service.perform_service_action(service_id, action)
        db.record_audit(user, "admin", f"service_{action}", service_id, "ok", request.client.host if request.client else "")
        return res
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

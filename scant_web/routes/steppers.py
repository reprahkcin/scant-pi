"""Stepper motor API routes — move, home, status."""

import logging
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter()
log = logging.getLogger(__name__)


class MoveRequest(BaseModel):
    position: int
    block: bool = True


def _ctrl():
    from scant_web.app import controller
    return controller


@router.get("/status")
def stepper_status():
    """Get positions and connection status for all axes."""
    ctrl = _ctrl()
    return {
        "positions": ctrl.get_all_positions(),
        "connected": ctrl.get_connection_status(),
    }


@router.post("/{axis}/move")
def move_axis(axis: str, req: MoveRequest):
    """Move an axis to an absolute position."""
    ctrl = _ctrl()
    try:
        ax = ctrl.get_axis(axis)
    except ValueError as e:
        raise HTTPException(400, str(e))

    if not ax.connected:
        raise HTTPException(503, f"Axis {axis} not connected")

    try:
        ax.move_to(req.position, block=req.block)
        return {"axis": axis, "position": ax.get_position()}
    except Exception as e:
        raise HTTPException(500, str(e))


@router.post("/{axis}/home")
def home_axis(axis: str):
    """Home an axis using its limit switch."""
    ctrl = _ctrl()
    try:
        ax = ctrl.get_axis(axis)
    except ValueError as e:
        raise HTTPException(400, str(e))

    if not ax.connected:
        raise HTTPException(503, f"Axis {axis} not connected")

    try:
        direction = "forward" if axis.lower() == "z" else "reverse"
        ax.home(direction=direction)
        return {"axis": axis, "position": 0}
    except Exception as e:
        raise HTTPException(500, str(e))


@router.post("/deenergize")
def deenergize_all():
    """De-energize all motors."""
    ctrl = _ctrl()
    ctrl.deenergize_all()
    return {"status": "deenergized"}


@router.post("/configure")
def configure_all():
    """Apply saved configuration to all stepper drivers."""
    ctrl = _ctrl()
    try:
        ctrl.configure_all()
        return {"status": "configured"}
    except Exception as e:
        raise HTTPException(500, str(e))


@router.post("/home-all")
def home_all_axes():
    """Home all axes sequentially."""
    ctrl = _ctrl()
    try:
        ctrl.home_all()
        return {"status": "homed", "positions": ctrl.get_all_positions()}
    except Exception as e:
        raise HTTPException(500, str(e))


@router.get("/devices")
def list_devices():
    """List connected Pololu Tic devices."""
    from scant_core.scanner_controller import ScannerController
    return {"devices": ScannerController.list_devices()}

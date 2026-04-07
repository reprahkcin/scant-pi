"""Scanner API routes — start/stop/pause scan, real-time status via SSE."""

import asyncio
import json
import logging

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

router = APIRouter()
log = logging.getLogger(__name__)

# Last status update (set by the scanner callback)
_last_status = {}


def _get_scanner():
    from scant_web.app import scanner
    return scanner


def _status_callback(status):
    global _last_status
    _last_status = status


@router.post("/start")
def start_scan():
    """Start the scanning process."""
    scanner = _get_scanner()
    from scant_web.app import camera

    if not camera.is_connected:
        raise HTTPException(503, "Camera not connected — connect first")

    try:
        scanner.on_status(_status_callback)
        scanner.start_scan()
        return {"status": "started"}
    except Exception as e:
        raise HTTPException(500, str(e))


@router.post("/pause")
def pause_scan():
    """Pause the scan after the current capture."""
    scanner = _get_scanner()
    scanner.pause_scan()
    return {"status": "paused"}


@router.post("/resume")
def resume_scan():
    """Resume a paused scan."""
    scanner = _get_scanner()
    scanner.resume_scan()
    return {"status": "resumed"}


@router.post("/abort")
def abort_scan():
    """Abort the scan and de-energize motors."""
    scanner = _get_scanner()
    scanner.abort_scan()
    return {"status": "aborting"}


@router.get("/status")
def scan_status():
    """Get current scan status."""
    scanner = _get_scanner()
    return scanner.get_status()


@router.get("/stream")
async def scan_status_stream():
    """Server-Sent Events stream of scan progress."""
    scanner = _get_scanner()

    async def event_generator():
        last_captured = -1
        while True:
            status = scanner.get_status()
            # Only send when something changed
            if status["captured_images"] != last_captured or status["state"] != "running":
                data = json.dumps(status)
                yield f"data: {data}\n\n"
                last_captured = status["captured_images"]

                # Stop streaming when scan is done
                if status["state"] in ("completed", "error", "idle"):
                    yield f"data: {json.dumps(status)}\n\n"
                    break

            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

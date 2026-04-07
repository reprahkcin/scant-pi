"""Camera API routes — preview stream, capture, settings."""

import io
import logging
import time

import cv2
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse, JSONResponse

router = APIRouter()
log = logging.getLogger(__name__)


def _app():
    from scant_web.app import camera, config
    return camera, config


@router.get("/stream")
def camera_stream():
    """MJPEG live preview stream."""
    cam, _ = _app()

    if not cam.is_connected:
        raise HTTPException(503, "Camera not connected")

    if not cam.is_streaming:
        try:
            cam.start_stream()
        except Exception as e:
            raise HTTPException(503, str(e))

    def generate():
        while True:
            frame = cam.get_frame()
            if frame is None:
                time.sleep(0.05)
                continue
            _, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n"
                + jpeg.tobytes()
                + b"\r\n"
            )
            time.sleep(0.066)  # ~15 fps

    return StreamingResponse(
        generate(),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


@router.post("/capture")
def capture_test_image():
    """Capture a single test image and return its path."""
    cam, cfg = _app()

    if not cam.is_connected:
        raise HTTPException(503, "Camera not connected")

    from pathlib import Path
    output_dir = Path(cfg["project"]["output_dir"]) / cfg["project"]["name"]
    output_dir.mkdir(parents=True, exist_ok=True)

    timestamp = int(time.time())
    path = output_dir / f"test_capture_{timestamp}.tif"

    try:
        saved = cam.capture_image(str(path))
        return {"path": saved}
    except Exception as e:
        raise HTTPException(500, str(e))


@router.get("/settings")
def get_camera_settings():
    """Get current camera settings."""
    cam, _ = _app()
    return cam.get_settings()


@router.put("/settings")
def update_camera_settings(settings: dict):
    """Update camera settings."""
    cam, _ = _app()
    cam.set_settings(settings)
    return cam.get_settings()


@router.post("/connect")
def connect_camera():
    """Connect to the Pi HQ Camera."""
    cam, _ = _app()
    try:
        cam.connect()
        return {"status": "connected"}
    except Exception as e:
        raise HTTPException(503, str(e))


@router.post("/disconnect")
def disconnect_camera():
    """Disconnect the camera."""
    cam, _ = _app()
    cam.disconnect()
    return {"status": "disconnected"}


@router.get("/status")
def camera_status():
    """Camera connection and streaming status."""
    cam, _ = _app()
    return {
        "connected": cam.is_connected,
        "streaming": cam.is_streaming,
    }


@router.get("/devices")
def list_cameras():
    """List detected Pi cameras."""
    from scant_core.camera.picamera_hq import PiCameraHQ
    return {"cameras": PiCameraHQ.detect_cameras()}

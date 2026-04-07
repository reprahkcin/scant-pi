"""FastAPI application for scant-pi web interface."""

import logging

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pathlib import Path

from scant_core.config import get_default_config, load_config, save_config
from scant_core.scanner_controller import ScannerController
from scant_core.camera.picamera_hq import PiCameraHQ
from scant_core.scanner import Scanner

log = logging.getLogger(__name__)

app = FastAPI(title="scant-pi", version="0.1.0")

# Static files and templates
_web_dir = Path(__file__).parent
app.mount("/static", StaticFiles(directory=_web_dir / "static"), name="static")
templates = Jinja2Templates(directory=_web_dir / "templates")

# ── Shared application state ──────────────────────────────────────
# These are initialized once and shared across routes.

config = get_default_config()
controller = ScannerController(config)
camera = PiCameraHQ(config)
scanner = Scanner(config, controller, camera)

# Config file path (set when a project is loaded)
config_path = None


def reload_config(new_config):
    """Replace the global config and rebuild controller/scanner."""
    global config, controller, scanner
    config = new_config
    controller = ScannerController(config)
    scanner = Scanner(config, controller, camera)


# ── Register route modules ────────────────────────────────────────
from scant_web.routes import camera as camera_routes   # noqa: E402
from scant_web.routes import steppers as stepper_routes  # noqa: E402
from scant_web.routes import scanner as scanner_routes  # noqa: E402
from scant_web.routes import config as config_routes    # noqa: E402
from scant_web.routes import storage as storage_routes  # noqa: E402

app.include_router(camera_routes.router, prefix="/api/camera", tags=["camera"])
app.include_router(stepper_routes.router, prefix="/api/steppers", tags=["steppers"])
app.include_router(scanner_routes.router, prefix="/api/scanner", tags=["scanner"])
app.include_router(config_routes.router, prefix="/api/config", tags=["config"])
app.include_router(storage_routes.router, prefix="/api/storage", tags=["storage"])


# ── HTML page route ───────────────────────────────────────────────
from fastapi import Request  # noqa: E402


@app.get("/")
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


# ── Lifecycle ─────────────────────────────────────────────────────
@app.on_event("shutdown")
def shutdown():
    log.info("Shutting down — releasing hardware")
    try:
        camera.disconnect()
    except Exception:
        pass
    try:
        controller.deenergize_all()
    except Exception:
        pass

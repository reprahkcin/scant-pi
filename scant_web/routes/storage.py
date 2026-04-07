"""Storage API routes — list drives, check space, browse images."""

import logging
from pathlib import Path

from fastapi import APIRouter, HTTPException

router = APIRouter()
log = logging.getLogger(__name__)


@router.get("/devices")
def list_drives():
    """List mounted removable drives with space info."""
    from scant_core.storage import find_removable_drives
    return {"drives": find_removable_drives()}


@router.get("/space")
def get_space():
    """Get disk space for the current output directory."""
    from scant_web.app import config
    from scant_core.storage import get_drive_space

    output_dir = config["project"]["output_dir"]
    space = get_drive_space(output_dir)
    if space is None:
        raise HTTPException(404, f"Cannot stat {output_dir}")
    return space


@router.get("/estimate")
def estimate_storage():
    """Estimate storage needed for the current scan config."""
    from scant_web.app import config
    from scant_core.storage import estimate_scan_storage, check_sufficient_space

    estimate = estimate_scan_storage(config)
    output_dir = config["project"]["output_dir"]
    ok, message = check_sufficient_space(config, output_dir)
    estimate["sufficient"] = ok
    estimate["message"] = message
    return estimate


@router.get("/images/{project_name}")
def list_project_images(project_name: str):
    """List captured images for a project."""
    from scant_web.app import config

    output_dir = Path(config["project"]["output_dir"])

    # Sanitize project name
    safe_name = Path(project_name).name
    project_dir = output_dir / safe_name
    raw_dir = project_dir / "RAW"

    if not raw_dir.is_dir():
        raise HTTPException(404, f"No RAW directory for project '{safe_name}'")

    images = sorted(str(p.name) for p in raw_dir.iterdir() if p.suffix.lower() in (".tif", ".tiff", ".png", ".jpg"))
    return {"project": safe_name, "count": len(images), "images": images}

"""Configuration API routes — load, save, project management."""

import logging
from pathlib import Path

from fastapi import APIRouter, HTTPException

router = APIRouter()
log = logging.getLogger(__name__)


def _app_state():
    from scant_web import app as app_module
    return app_module


@router.get("/")
def get_config():
    """Return the current configuration."""
    state = _app_state()
    return state.config


@router.put("/")
def update_config(new_config: dict):
    """Update the current configuration."""
    state = _app_state()
    state.reload_config(new_config)
    return state.config


@router.post("/save")
def save_current_config():
    """Save current config to the project directory."""
    state = _app_state()
    from scant_core.config import save_config, create_project

    try:
        project_dir = create_project(state.config)
        return {"saved_to": str(project_dir / "config.yaml")}
    except Exception as e:
        raise HTTPException(500, str(e))


@router.post("/load")
def load_config_from_file(body: dict):
    """Load config from a YAML file path.

    Body: {"path": "/path/to/config.yaml"}
    """
    path = body.get("path")
    if not path:
        raise HTTPException(400, "Missing 'path' in request body")

    from scant_core.config import load_config

    try:
        new_config = load_config(path)
        state = _app_state()
        state.reload_config(new_config)
        state.config_path = path
        return state.config
    except FileNotFoundError:
        raise HTTPException(404, f"Config file not found: {path}")
    except Exception as e:
        raise HTTPException(500, str(e))


@router.post("/project")
def create_new_project(body: dict):
    """Create a new project.

    Body: {"name": "my_specimen", "output_dir": "/media/pi/USB"}
    """
    state = _app_state()

    name = body.get("name")
    output_dir = body.get("output_dir")

    if name:
        state.config["project"]["name"] = name
    if output_dir:
        state.config["project"]["output_dir"] = output_dir

    from scant_core.config import create_project

    try:
        project_dir = create_project(state.config)
        return {"project_dir": str(project_dir)}
    except Exception as e:
        raise HTTPException(500, str(e))

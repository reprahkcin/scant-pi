"""Configuration management for scant-pi.

Handles loading, saving, and validating YAML project configurations.
Adapted from the scAnt project's config schema with Pi HQ Camera support.
"""

import os
import copy
from pathlib import Path

import yaml


DEFAULT_CONFIG = {
    "project": {
        "name": "untitled",
        "output_dir": "/media",
    },
    "camera": {
        "type": "PI_HQ",
        "exposure_time_us": 10000,
        "analogue_gain": 1.0,
        "colour_gain_red": 1.5,
        "colour_gain_blue": 1.5,
        "awb_enable": False,
        "ae_enable": False,
        "sharpness": 1.0,
        "contrast": 1.0,
        "brightness": 0.0,
    },
    "steppers": {
        "x_axis": {
            "id": "",
            "step_mode": 8,
            "current_ma": 174,
            "max_accel": 100000,
            "max_speed": 1000000,
        },
        "y_axis": {
            "id": "",
            "step_mode": 8,
            "current_ma": 174,
            "max_accel": 100000,
            "max_speed": 1000000,
        },
        "z_axis": {
            "id": "",
            "step_mode": 8,
            "current_ma": 343,
            "max_accel": 10000,
            "max_speed": 60000000,
        },
    },
    "scan": {
        "x_min": 0,
        "x_max": 200,
        "x_step": 50,
        "y_min": 0,
        "y_max": 200,
        "y_step": 40,
        "z_min": -25000,
        "z_max": -15000,
        "z_step": 500,
    },
    "network": {
        "host": "0.0.0.0",
        "port": 8000,
    },
    "exif": {
        "make": "Raspberry Pi",
        "model": "HQ Camera",
        "lens": "",
        "lens_manufacturer": "",
        "focal_length": 0.0,
        "focal_length_35mm": 0.0,
    },
}


def get_default_config():
    """Return a deep copy of the default configuration."""
    return copy.deepcopy(DEFAULT_CONFIG)


def load_config(path):
    """Load a YAML configuration file and merge with defaults.

    Missing keys are filled from DEFAULT_CONFIG so partial configs are valid.
    """
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Config file not found: {path}")

    with open(path, "r") as f:
        user_config = yaml.safe_load(f) or {}

    merged = get_default_config()
    _deep_merge(merged, user_config)
    return merged


def save_config(config, path):
    """Save a configuration dict to a YAML file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with open(path, "w") as f:
        yaml.dump(config, f, default_flow_style=False, sort_keys=False)


def create_project(config):
    """Create the project output directory structure.

    Returns the project directory path.
    """
    output_dir = Path(config["project"]["output_dir"])
    project_name = config["project"]["name"]
    project_dir = output_dir / project_name

    raw_dir = project_dir / "RAW"
    raw_dir.mkdir(parents=True, exist_ok=True)

    # Save config into the project directory
    save_config(config, project_dir / "config.yaml")

    return project_dir


def _deep_merge(base, override):
    """Recursively merge override dict into base dict (in-place)."""
    for key, value in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value

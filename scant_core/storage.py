"""Removable storage detection and management.

Detects mounted USB drives, reports available space, and estimates
storage required for a scan based on resolution and scan parameters.
"""

import logging
import os
import shutil
from pathlib import Path

log = logging.getLogger(__name__)

# Common mount points for removable media on Raspberry Pi OS
MEDIA_DIRS = ["/media", "/mnt"]


def find_removable_drives():
    """Detect mounted removable drives.

    Returns a list of dicts with 'path', 'name', 'total', 'used', 'free' (bytes).
    """
    drives = []
    seen = set()

    for media_dir in MEDIA_DIRS:
        media_path = Path(media_dir)
        if not media_path.is_dir():
            continue

        # Check one level deep (e.g., /media/pi/USBDRIVE)
        for child in media_path.iterdir():
            if child.is_dir():
                # Could be a user dir like /media/pi — check one more level
                if child.is_mount():
                    _add_drive(drives, seen, child)
                else:
                    for grandchild in child.iterdir():
                        if grandchild.is_dir() and grandchild.is_mount():
                            _add_drive(drives, seen, grandchild)

    return drives


def _add_drive(drives, seen, mount_path):
    """Add a drive to the list if not already seen."""
    real = str(mount_path.resolve())
    if real in seen:
        return
    seen.add(real)

    try:
        usage = shutil.disk_usage(str(mount_path))
        drives.append({
            "path": str(mount_path),
            "name": mount_path.name,
            "total": usage.total,
            "used": usage.used,
            "free": usage.free,
        })
    except OSError as e:
        log.warning("Could not stat %s: %s", mount_path, e)


def get_drive_space(path):
    """Get disk usage for a specific path.

    Returns dict with 'total', 'used', 'free' (bytes), or None.
    """
    try:
        usage = shutil.disk_usage(str(path))
        return {
            "path": str(path),
            "total": usage.total,
            "used": usage.used,
            "free": usage.free,
        }
    except OSError:
        return None


def estimate_scan_storage(config, bytes_per_image=None):
    """Estimate total storage needed for a scan.

    Args:
        config: scant-pi config dict.
        bytes_per_image: Average bytes per captured .tif image.
            Defaults to ~35 MB (4056x3040 x 3 channels, uncompressed).

    Returns:
        Dict with 'num_images', 'bytes_total', 'bytes_human'.
    """
    scan = config["scan"]

    def count_steps(vmin, vmax, step):
        if step <= 0:
            return 1
        return max(1, int((vmax - vmin) / step) + 1)

    nx = count_steps(scan["x_min"], scan["x_max"], scan["x_step"])
    ny = count_steps(scan["y_min"], scan["y_max"], scan["y_step"])
    nz = count_steps(scan["z_min"], scan["z_max"], scan["z_step"])

    num_images = nx * ny * nz

    # HQ Camera: 4056 x 3040 x 3 bytes ≈ 37 MB uncompressed
    # TIFF with compression ≈ 25-35 MB
    if bytes_per_image is None:
        bytes_per_image = 35_000_000

    total = num_images * bytes_per_image

    return {
        "num_positions": nx * ny,
        "images_per_position": nz,
        "num_images": num_images,
        "bytes_total": total,
        "human_total": _human_bytes(total),
    }


def check_sufficient_space(config, output_path):
    """Check if there's enough space for the scan.

    Returns (ok: bool, message: str).
    """
    estimate = estimate_scan_storage(config)
    space = get_drive_space(output_path)

    if space is None:
        return False, f"Cannot read disk space for {output_path}"

    if estimate["bytes_total"] > space["free"]:
        return False, (
            f"Insufficient space: scan needs ~{estimate['human_total']} "
            f"but only {_human_bytes(space['free'])} free on {output_path}"
        )

    return True, (
        f"OK: scan needs ~{estimate['human_total']}, "
        f"{_human_bytes(space['free'])} available"
    )


def _human_bytes(n):
    """Format bytes as human-readable string."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"

#!/usr/bin/env python3
"""Processing companion script for scant-pi scans.

Run this on your processing PC after transferring the USB drive.
Reads scan_manifest.json and runs:
  1. Focus checking (Laplacian variance filter)
  2. Focus stacking (via external 'focus-stack' or 'enfuse')
  3. Alpha masking (background removal)

Based on scAnt's processStack.py
(https://github.com/evo-biomech/scAnt)

Usage:
    python process_scan.py /path/to/project_dir
    python process_scan.py /path/to/project_dir --threshold 10.0 --no-mask
"""

import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)


def focus_measure(image_path):
    """Compute Laplacian variance as a measure of image sharpness."""
    img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return 0.0
    return cv2.Laplacian(img, cv2.CV_64F).var()


def filter_focus_stack(image_paths, threshold=10.0):
    """Remove out-of-focus images from a stack.

    Returns list of paths that pass the focus threshold.
    """
    passed = []
    for p in image_paths:
        score = focus_measure(p)
        if score >= threshold:
            passed.append(p)
            log.debug("  PASS %.1f: %s", score, p.name)
        else:
            log.debug("  FAIL %.1f: %s", score, p.name)

    if not passed:
        log.warning("  All images below threshold %.1f — keeping all", threshold)
        return image_paths

    log.info("  Focus filter: %d/%d passed (threshold=%.1f)",
             len(passed), len(image_paths), threshold)
    return passed


def stack_images(image_paths, output_path):
    """Stack a set of images using focus-stack or enfuse.

    Tries 'focus-stack' first (faster), falls back to enfuse.
    """
    if not image_paths:
        return None

    if len(image_paths) == 1:
        shutil.copy2(str(image_paths[0]), str(output_path))
        return output_path

    str_paths = [str(p) for p in image_paths]

    # Try focus-stack (PetteriAimonen)
    if shutil.which("focus-stack"):
        cmd = ["focus-stack", "--output", str(output_path)] + str_paths
        log.info("  Stacking with focus-stack (%d images)...", len(image_paths))
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0 and output_path.exists():
            return output_path
        log.warning("  focus-stack failed: %s", result.stderr.strip())

    # Fallback to enfuse (via hugin)
    if shutil.which("enfuse"):
        cmd = [
            "enfuse",
            "--exposure-weight=0",
            "--saturation-weight=0",
            "--contrast-weight=1",
            "--hard-mask",
            f"--output={output_path}",
        ] + str_paths
        log.info("  Stacking with enfuse (%d images)...", len(image_paths))
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0 and output_path.exists():
            return output_path
        log.warning("  enfuse failed: %s", result.stderr.strip())

    log.error("  No stacking tool available. Install 'focus-stack' or 'enfuse'.")
    return None


def create_mask(image_path, output_path, thresh_min=215, thresh_max=240,
                min_artifact=500):
    """Create an alpha mask to remove the background.

    Uses adaptive thresholding on the grey background, then cleans up
    with morphological operations and connected component analysis.
    """
    img = cv2.imread(str(image_path))
    if img is None:
        return None

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # Threshold to find background (light grey)
    _, bg_mask = cv2.threshold(gray, thresh_min, 255, cv2.THRESH_BINARY)

    # Invert to get foreground
    fg_mask = cv2.bitwise_not(bg_mask)

    # Clean up with morphological operations
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN, kernel, iterations=1)

    # Remove small artifacts via connected components
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(
        fg_mask, connectivity=8
    )
    clean_mask = np.zeros_like(fg_mask)
    for i in range(1, num_labels):
        if stats[i, cv2.CC_STAT_AREA] >= min_artifact:
            clean_mask[labels == i] = 255

    cv2.imwrite(str(output_path), clean_mask)
    log.info("  Mask saved: %s", output_path.name)
    return output_path


def create_cutout(image_path, mask_path, output_path):
    """Apply mask to create a cutout image with transparent background."""
    img = cv2.imread(str(image_path), cv2.IMREAD_UNCHANGED)
    mask = cv2.imread(str(mask_path), cv2.IMREAD_GRAYSCALE)

    if img is None or mask is None:
        return None

    # Add alpha channel
    if img.shape[2] == 3:
        b, g, r = cv2.split(img)
        cutout = cv2.merge([b, g, r, mask])
    else:
        cutout = img.copy()
        cutout[:, :, 3] = mask

    cv2.imwrite(str(output_path), cutout)
    log.info("  Cutout saved: %s", output_path.name)
    return output_path


def process_project(project_dir, threshold=10.0, do_mask=True,
                    mask_min=215, mask_max=240):
    """Process all stacks in a scant-pi project directory."""
    project_dir = Path(project_dir)
    raw_dir = project_dir / "RAW"
    stacked_dir = project_dir / "stacked"
    stacked_dir.mkdir(exist_ok=True)

    # Load manifest
    manifest_path = project_dir / "scan_manifest.json"
    if manifest_path.exists():
        with open(manifest_path) as f:
            manifest = json.load(f)
        log.info("Loaded manifest: %s (%d images)",
                 manifest.get("project_name", "?"),
                 manifest.get("total_images", 0))
    else:
        manifest = None
        log.info("No manifest found, scanning RAW directory...")

    # Group images by X/Y position
    stacks = {}
    for img_file in sorted(raw_dir.glob("*.tif")):
        # Parse filename: _x_NNNNN_y_NNNNN_step_NNNNN.tif
        name = img_file.stem
        parts = name.split("_")
        try:
            x_idx = parts.index("x") + 1
            y_idx = parts.index("y") + 1
            xy_key = f"x_{parts[x_idx]}_y_{parts[y_idx]}"
        except (ValueError, IndexError):
            xy_key = name
        stacks.setdefault(xy_key, []).append(img_file)

    log.info("Found %d stacks to process", len(stacks))

    for stack_key, images in stacks.items():
        log.info("Processing stack: %s (%d images)", stack_key, len(images))

        # 1. Focus check
        focused = filter_focus_stack(images, threshold)

        # 2. Stack
        stacked_path = stacked_dir / f"{stack_key}.tif"
        result = stack_images(focused, stacked_path)
        if result is None:
            log.error("  Stacking failed for %s", stack_key)
            continue

        # 3. Mask
        if do_mask:
            mask_path = stacked_dir / f"{stack_key}_mask.png"
            create_mask(stacked_path, mask_path,
                        thresh_min=mask_min, thresh_max=mask_max)

            cutout_path = stacked_dir / f"{stack_key}_cutout.png"
            create_cutout(stacked_path, mask_path, cutout_path)

    log.info("Processing complete. Output: %s", stacked_dir)


def main():
    parser = argparse.ArgumentParser(
        description="Process scant-pi scan data (focus stack + mask)"
    )
    parser.add_argument("project_dir", help="Path to the project directory")
    parser.add_argument(
        "-t", "--threshold", type=float, default=10.0,
        help="Focus threshold (Laplacian variance). Default: 10.0"
    )
    parser.add_argument(
        "--no-mask", action="store_true",
        help="Skip masking step"
    )
    parser.add_argument(
        "--mask-min", type=int, default=215,
        help="Background threshold min (0-255). Default: 215"
    )
    parser.add_argument(
        "--mask-max", type=int, default=240,
        help="Background threshold max (0-255). Default: 240"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="Enable debug logging"
    )

    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    project = Path(args.project_dir)
    if not project.is_dir():
        log.error("Project directory not found: %s", project)
        sys.exit(1)

    if not (project / "RAW").is_dir():
        log.error("No RAW directory in %s", project)
        sys.exit(1)

    process_project(
        project,
        threshold=args.threshold,
        do_mask=not args.no_mask,
        mask_min=args.mask_min,
        mask_max=args.mask_max,
    )


if __name__ == "__main__":
    main()

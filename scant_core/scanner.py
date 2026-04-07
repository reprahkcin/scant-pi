"""Scan orchestrator — runs the automated X/Y/Z capture process.

Adapted from scAnt's runScanAndReport_threaded scanning logic.
Runs in a background thread and provides status updates via callbacks.
"""

import json
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from .config import save_config
from .storage import check_sufficient_space

log = logging.getLogger(__name__)


class ScanState:
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    ABORTING = "aborting"
    COMPLETED = "completed"
    ERROR = "error"


class Scanner:
    """Orchestrates a full 3D scan by coordinating stepper motors and camera."""

    def __init__(self, config, controller, camera):
        """
        Args:
            config: scant-pi config dict.
            controller: ScannerController instance.
            camera: BaseCamera instance (connected).
        """
        self.config = config
        self.controller = controller
        self.camera = camera

        self._state = ScanState.IDLE
        self._lock = threading.Lock()
        self._pause_event = threading.Event()
        self._pause_event.set()  # Not paused initially
        self._abort_flag = False
        self._thread = None

        # Progress tracking
        self._total_images = 0
        self._captured_images = 0
        self._current_x = 0
        self._current_y = 0
        self._current_z = 0
        self._start_time = None
        self._status_callback = None

    @property
    def state(self):
        return self._state

    def on_status(self, callback):
        """Register a callback for status updates.

        callback(status_dict) is called after each image capture.
        """
        self._status_callback = callback

    def start_scan(self):
        """Start the scan in a background thread."""
        if self._state == ScanState.RUNNING:
            raise RuntimeError("Scan already running")

        self._abort_flag = False
        self._pause_event.set()
        self._captured_images = 0
        self._start_time = time.monotonic()
        self._state = ScanState.RUNNING

        self._thread = threading.Thread(target=self._scan_loop, daemon=True)
        self._thread.start()
        log.info("Scan started")

    def pause_scan(self):
        """Pause the scan after the current capture completes."""
        if self._state == ScanState.RUNNING:
            self._pause_event.clear()
            self._state = ScanState.PAUSED
            log.info("Scan paused")

    def resume_scan(self):
        """Resume a paused scan."""
        if self._state == ScanState.PAUSED:
            self._state = ScanState.RUNNING
            self._pause_event.set()
            log.info("Scan resumed")

    def abort_scan(self):
        """Abort the scan. Motors will be de-energized."""
        self._abort_flag = True
        self._pause_event.set()  # Unblock if paused
        self._state = ScanState.ABORTING
        log.info("Scan abort requested")

    def get_status(self):
        """Return current scan status as a dict."""
        elapsed = 0
        eta = None
        if self._start_time and self._state in (ScanState.RUNNING, ScanState.PAUSED):
            elapsed = time.monotonic() - self._start_time
            if self._captured_images > 0:
                per_image = elapsed / self._captured_images
                remaining = self._total_images - self._captured_images
                eta = per_image * remaining

        return {
            "state": self._state,
            "total_images": self._total_images,
            "captured_images": self._captured_images,
            "progress_pct": (
                round(100 * self._captured_images / self._total_images, 1)
                if self._total_images > 0 else 0
            ),
            "current_position": {
                "x": self._current_x,
                "y": self._current_y,
                "z": self._current_z,
            },
            "elapsed_s": round(elapsed, 1),
            "eta_s": round(eta, 1) if eta else None,
        }

    def _scan_loop(self):
        """The main scanning loop — runs in a background thread."""
        scan = self.config["scan"]
        project_dir = (
            Path(self.config["project"]["output_dir"])
            / self.config["project"]["name"]
        )
        raw_dir = project_dir / "RAW"
        raw_dir.mkdir(parents=True, exist_ok=True)

        # Save config to project dir
        save_config(self.config, project_dir / "config.yaml")

        # Build position lists
        x_positions = self._range(scan["x_min"], scan["x_max"], scan["x_step"])
        y_positions = self._range(scan["y_min"], scan["y_max"], scan["y_step"])
        z_positions = self._range(scan["z_min"], scan["z_max"], scan["z_step"])

        self._total_images = len(x_positions) * len(y_positions) * len(z_positions)
        self._captured_images = 0

        # Check storage
        ok, msg = check_sufficient_space(self.config, str(project_dir))
        if not ok:
            log.error("Storage check failed: %s", msg)
            self._state = ScanState.ERROR
            self._emit_status()
            return

        log.info(
            "Scan plan: %d X × %d Y × %d Z = %d images",
            len(x_positions), len(y_positions), len(z_positions),
            self._total_images,
        )

        manifest_images = []
        scan_start = datetime.now(timezone.utc).isoformat()

        try:
            for xi, x_pos in enumerate(x_positions):
                if self._abort_flag:
                    break

                self.controller.x.move_to(x_pos)
                self._current_x = x_pos

                for yi, y_pos in enumerate(y_positions):
                    if self._abort_flag:
                        break

                    self.controller.y.move_to(y_pos)
                    self._current_y = y_pos

                    # Collect Z-stack filenames for this X/Y position
                    stack_files = []

                    for zi, z_pos in enumerate(z_positions):
                        if self._abort_flag:
                            break

                        # Wait if paused
                        self._pause_event.wait()
                        if self._abort_flag:
                            break

                        self.controller.z.move_to(z_pos)
                        self._current_z = z_pos

                        # Settle time for vibration damping
                        time.sleep(0.1)

                        # Capture image
                        filename = (
                            f"_x_{x_pos:05d}_y_{y_pos:05d}"
                            f"_step_{zi:05d}.tif"
                        )
                        filepath = raw_dir / filename

                        self.camera.capture_image(str(filepath))
                        stack_files.append(filename)
                        manifest_images.append({
                            "filename": filename,
                            "x": x_pos,
                            "y": y_pos,
                            "z": z_pos,
                            "z_index": zi,
                        })

                        self._captured_images += 1
                        self._emit_status()

                        log.debug(
                            "Captured %d/%d: %s",
                            self._captured_images,
                            self._total_images,
                            filename,
                        )

            # Write scan manifest for the processing PC
            manifest = {
                "scan_start": scan_start,
                "scan_end": datetime.now(timezone.utc).isoformat(),
                "project_name": self.config["project"]["name"],
                "config": self.config,
                "total_images": self._captured_images,
                "aborted": self._abort_flag,
                "images": manifest_images,
            }
            manifest_path = project_dir / "scan_manifest.json"
            with open(manifest_path, "w") as f:
                json.dump(manifest, f, indent=2)
            log.info("Scan manifest written: %s", manifest_path)

            if self._abort_flag:
                self._state = ScanState.IDLE
                log.info("Scan aborted after %d images", self._captured_images)
            else:
                self._state = ScanState.COMPLETED
                log.info("Scan completed: %d images", self._captured_images)

        except Exception as e:
            log.exception("Scan failed: %s", e)
            self._state = ScanState.ERROR
        finally:
            # De-energize motors for safety
            try:
                self.controller.deenergize_all()
            except Exception:
                pass
            self._emit_status()

    def _emit_status(self):
        """Notify the status callback if registered."""
        if self._status_callback:
            try:
                self._status_callback(self.get_status())
            except Exception:
                pass

    @staticmethod
    def _range(vmin, vmax, step):
        """Generate a list of positions from min to max (inclusive)."""
        if step <= 0:
            return [vmin]
        positions = []
        pos = vmin
        while pos <= vmax:
            positions.append(int(pos))
            pos += step
        return positions

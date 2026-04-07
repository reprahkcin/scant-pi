"""Raspberry Pi HQ Camera backend using picamera2.

Provides dual-configuration operation:
  - Preview config: low-res stream for live viewing (~640x480)
  - Still config: full-resolution capture (4056x3040 on HQ Camera)

The camera stays in preview mode during normal operation and switches
to still mode only when capturing a full-res image, then switches back.
"""

import logging
import threading
import time
from pathlib import Path

import cv2
import numpy as np

from .base import BaseCamera

log = logging.getLogger(__name__)

# Import picamera2 — will fail on non-Pi systems
try:
    from picamera2 import Picamera2
    HAS_PICAMERA2 = True
except ImportError:
    HAS_PICAMERA2 = False
    Picamera2 = None


PREVIEW_SIZE = (640, 480)


class PiCameraHQ(BaseCamera):
    """Raspberry Pi HQ Camera (IMX477) via picamera2/libcamera."""

    def __init__(self, config=None):
        self._picam2 = None
        self._connected = False
        self._streaming = False
        self._lock = threading.Lock()
        self._frame = None
        self._frame_event = threading.Event()

        # Default settings
        self._settings = {
            "exposure_time_us": 10000,
            "analogue_gain": 1.0,
            "colour_gain_red": 1.5,
            "colour_gain_blue": 1.5,
            "awb_enable": False,
            "ae_enable": False,
            "sharpness": 1.0,
            "contrast": 1.0,
            "brightness": 0.0,
        }

        if config and "camera" in config:
            cam = config["camera"]
            for key in self._settings:
                if key in cam:
                    self._settings[key] = cam[key]

    def connect(self):
        if not HAS_PICAMERA2:
            raise RuntimeError(
                "picamera2 is not installed. "
                "Install with: sudo apt install python3-picamera2"
            )

        with self._lock:
            if self._connected:
                return

            cameras = Picamera2.global_camera_info()
            if not cameras:
                raise RuntimeError("No camera detected. Check the ribbon cable.")

            log.info("Detected cameras: %s", cameras)
            self._picam2 = Picamera2()

            # Create preview config (low-res for streaming)
            self._preview_config = self._picam2.create_preview_configuration(
                main={"size": PREVIEW_SIZE, "format": "RGB888"}
            )

            # Create still config (full sensor resolution)
            self._still_config = self._picam2.create_still_configuration(
                main={"format": "RGB888"}
            )

            self._connected = True
            log.info("Pi HQ Camera connected")

    def disconnect(self):
        with self._lock:
            if self._streaming:
                self._stop_stream_unlocked()
            if self._picam2:
                self._picam2.close()
                self._picam2 = None
            self._connected = False
            log.info("Pi HQ Camera disconnected")

    def start_stream(self):
        with self._lock:
            if not self._connected:
                raise RuntimeError("Camera not connected")
            if self._streaming:
                return

            self._picam2.configure(self._preview_config)
            self._apply_controls()
            self._picam2.start()
            self._streaming = True
            log.info("Preview stream started")

    def stop_stream(self):
        with self._lock:
            self._stop_stream_unlocked()

    def _stop_stream_unlocked(self):
        if self._streaming and self._picam2:
            self._picam2.stop()
            self._streaming = False
            log.info("Preview stream stopped")

    def get_frame(self):
        """Grab a preview frame as BGR numpy array."""
        with self._lock:
            if not self._streaming or not self._picam2:
                return None
            try:
                # capture_array returns RGB; convert to BGR for OpenCV compat
                frame_rgb = self._picam2.capture_array()
                return cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)
            except Exception as e:
                log.warning("Failed to capture preview frame: %s", e)
                return None

    def capture_image(self, path):
        """Capture a full-resolution still and save as TIFF.

        Switches from preview to still mode, captures, then switches back.
        """
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)

        with self._lock:
            if not self._connected:
                raise RuntimeError("Camera not connected")

            was_streaming = self._streaming

            if was_streaming:
                # Switch to still config for full-res capture
                self._picam2.stop()

            self._picam2.configure(self._still_config)
            self._apply_controls()
            self._picam2.start()

            # Allow auto-exposure/gain to settle even in manual mode
            time.sleep(0.3)

            frame_rgb = self._picam2.capture_array()
            frame_bgr = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)

            self._picam2.stop()

            # Save as lossless TIFF
            suffix = path.suffix.lower()
            if suffix in (".tif", ".tiff"):
                cv2.imwrite(str(path), frame_bgr)
            elif suffix == ".png":
                cv2.imwrite(str(path), frame_bgr)
            else:
                # Default to TIFF
                tif_path = path.with_suffix(".tif")
                cv2.imwrite(str(tif_path), frame_bgr)
                path = tif_path

            if was_streaming:
                # Switch back to preview config
                self._picam2.configure(self._preview_config)
                self._apply_controls()
                self._picam2.start()
                self._streaming = True

            log.info("Captured still image: %s (%s)", path, frame_bgr.shape)
            return str(path)

    def get_settings(self):
        return dict(self._settings)

    def set_settings(self, settings):
        for key, value in settings.items():
            if key in self._settings:
                self._settings[key] = value

        # Apply immediately if streaming
        with self._lock:
            if self._streaming and self._picam2:
                self._apply_controls()

    def _apply_controls(self):
        """Push current settings to the camera as libcamera controls."""
        if not self._picam2:
            return

        controls = {
            "ExposureTime": int(self._settings["exposure_time_us"]),
            "AnalogueGain": float(self._settings["analogue_gain"]),
            "Sharpness": float(self._settings["sharpness"]),
            "Contrast": float(self._settings["contrast"]),
            "Brightness": float(self._settings["brightness"]),
        }

        # Manual exposure control
        if not self._settings["ae_enable"]:
            controls["AeEnable"] = False
        else:
            controls["AeEnable"] = True

        # Manual white balance
        if not self._settings["awb_enable"]:
            controls["AwbEnable"] = False
            controls["ColourGains"] = (
                float(self._settings["colour_gain_red"]),
                float(self._settings["colour_gain_blue"]),
            )
        else:
            controls["AwbEnable"] = True

        self._picam2.set_controls(controls)

    @property
    def is_connected(self):
        return self._connected

    @property
    def is_streaming(self):
        return self._streaming

    @staticmethod
    def detect_cameras():
        """List available Pi cameras."""
        if not HAS_PICAMERA2:
            return []
        try:
            return Picamera2.global_camera_info()
        except Exception:
            return []

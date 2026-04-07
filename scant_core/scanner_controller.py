"""Pololu Tic stepper motor controller interface.

Controls 3 stepper axes (X, Y, Z) via the ticcmd command-line tool.
Adapted from scAnt's Scanner_Controller.py
(https://github.com/evo-biomech/scAnt).
"""

import logging
import subprocess
import time

log = logging.getLogger(__name__)


class StepperAxis:
    """Controls a single Pololu Tic stepper motor."""

    def __init__(self, name, device_id, step_mode=8, current_ma=174,
                 max_accel=100000, max_speed=1000000):
        self.name = name
        self.device_id = device_id
        self.step_mode = step_mode
        self.current_ma = current_ma
        self.max_accel = max_accel
        self.max_speed = max_speed
        self._position = 0

    def _run(self, *args):
        """Execute a ticcmd command for this device."""
        if not self.device_id:
            raise RuntimeError(f"No device ID configured for axis {self.name}")
        cmd = ["ticcmd"] + list(args) + ["-d", self.device_id]
        log.debug("ticcmd: %s", " ".join(cmd))
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        if result.returncode != 0:
            raise RuntimeError(
                f"ticcmd failed for axis {self.name}: {result.stderr.strip()}"
            )
        return result.stdout

    def configure(self):
        """Apply step mode, current limit, acceleration, and speed settings."""
        self._run("--step-mode", str(self.step_mode))
        self._run("--current", str(self.current_ma))
        self._run("--max-accel", str(self.max_accel))
        self._run("--max-decel", str(self.max_accel))
        self._run("--max-speed", str(self.max_speed))
        log.info("Configured axis %s (ID: %s)", self.name, self.device_id)

    def energize(self):
        """Energize the motor and exit safe-start mode."""
        self._run("--energize")
        self._run("--exit-safe-start")

    def deenergize(self):
        """De-energize the motor."""
        self._run("--deenergize")
        log.info("De-energized axis %s", self.name)

    def move_to(self, position, block=True, timeout=30):
        """Move to an absolute position.

        If block=True, waits until the target position is reached.
        """
        self.energize()
        self._run("--exit-safe-start")
        self._run("--position", str(int(position)), "--reset-command-timeout")
        log.debug("Axis %s moving to %d", self.name, position)

        if block:
            start = time.monotonic()
            while True:
                current = self.get_position()
                if current == int(position):
                    break
                if time.monotonic() - start > timeout:
                    raise TimeoutError(
                        f"Axis {self.name} did not reach {position} "
                        f"within {timeout}s (current: {current})"
                    )
                time.sleep(0.05)

        self._position = int(position)
        log.debug("Axis %s reached %d", self.name, self._position)

    def home(self, direction="reverse"):
        """Home the axis using the limit switch.

        direction: 'forward' or 'reverse'
        """
        self.energize()
        self._run("--exit-safe-start")
        if direction == "reverse":
            self._run("--home", "rev")
        else:
            self._run("--home", "fwd")

        log.info("Homing axis %s (%s)", self.name, direction)

        # Wait until homing completes
        start = time.monotonic()
        while True:
            status = self.get_status()
            if "Homing" not in status.get("operation_state", ""):
                break
            if time.monotonic() - start > 60:
                raise TimeoutError(f"Axis {self.name} homing timed out")
            time.sleep(0.1)

        self._run("--halt-and-set-position", "0")
        self._position = 0
        log.info("Axis %s homed", self.name)

    def halt(self):
        """Immediately stop the motor."""
        self._run("--halt-and-hold")

    def get_position(self):
        """Read current position from the driver."""
        output = self._run("--status")
        for line in output.splitlines():
            if "Current position" in line:
                return int(line.split()[-1])
        return self._position

    def get_status(self):
        """Get full status dict from the driver."""
        output = self._run("--status")
        status = {}
        for line in output.splitlines():
            if ":" in line:
                key, _, value = line.partition(":")
                key = key.strip().lower().replace(" ", "_")
                status[key] = value.strip()
        return status

    @property
    def connected(self):
        """Check if the device is reachable."""
        if not self.device_id:
            return False
        try:
            self._run("--status")
            return True
        except (RuntimeError, FileNotFoundError, subprocess.TimeoutExpired):
            return False


class ScannerController:
    """Manages all three stepper axes for the scAnt scanner."""

    def __init__(self, config):
        """Initialize from a scant-pi config dict."""
        sc = config["steppers"]
        self.x = StepperAxis(
            "X",
            sc["x_axis"]["id"],
            sc["x_axis"].get("step_mode", 8),
            sc["x_axis"].get("current_ma", 174),
            sc["x_axis"].get("max_accel", 100000),
            sc["x_axis"].get("max_speed", 1000000),
        )
        self.y = StepperAxis(
            "Y",
            sc["y_axis"]["id"],
            sc["y_axis"].get("step_mode", 8),
            sc["y_axis"].get("current_ma", 174),
            sc["y_axis"].get("max_accel", 100000),
            sc["y_axis"].get("max_speed", 1000000),
        )
        self.z = StepperAxis(
            "Z",
            sc["z_axis"]["id"],
            sc["z_axis"].get("step_mode", 8),
            sc["z_axis"].get("current_ma", 343),
            sc["z_axis"].get("max_accel", 10000),
            sc["z_axis"].get("max_speed", 60000000),
        )
        self.axes = {"x": self.x, "y": self.y, "z": self.z}

    def configure_all(self):
        """Apply saved configuration to all connected axes."""
        for axis in self.axes.values():
            if axis.device_id:
                axis.configure()

    def home_all(self):
        """Home all axes sequentially (Z first for safety, then X, then Y)."""
        if self.z.device_id:
            self.z.home(direction="forward")
        if self.x.device_id:
            self.x.home(direction="reverse")
        if self.y.device_id:
            self.y.home(direction="reverse")

    def deenergize_all(self):
        """De-energize all motors."""
        for axis in self.axes.values():
            if axis.device_id:
                try:
                    axis.deenergize()
                except Exception as e:
                    log.warning("Failed to de-energize %s: %s", axis.name, e)

    def get_axis(self, name):
        """Get an axis by name ('x', 'y', or 'z')."""
        name = name.lower()
        if name not in self.axes:
            raise ValueError(f"Unknown axis: {name}. Must be 'x', 'y', or 'z'.")
        return self.axes[name]

    def get_all_positions(self):
        """Return current positions of all axes."""
        positions = {}
        for name, axis in self.axes.items():
            if axis.device_id:
                try:
                    positions[name] = axis.get_position()
                except Exception:
                    positions[name] = None
            else:
                positions[name] = None
        return positions

    def get_connection_status(self):
        """Return connection status for all axes."""
        return {name: axis.connected for name, axis in self.axes.items()}

    @staticmethod
    def list_devices():
        """List all connected Pololu Tic devices."""
        try:
            result = subprocess.run(
                ["ticcmd", "--list"],
                capture_output=True, text=True, timeout=5
            )
            devices = []
            for line in result.stdout.strip().splitlines():
                if line.strip():
                    devices.append(line.strip())
            return devices
        except FileNotFoundError:
            log.error("ticcmd not found. Install Pololu Tic software.")
            return []
        except subprocess.TimeoutExpired:
            return []

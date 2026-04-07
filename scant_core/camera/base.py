"""Abstract base class for camera backends."""

from abc import ABC, abstractmethod


class BaseCamera(ABC):
    """Interface that all camera backends must implement."""

    @abstractmethod
    def connect(self):
        """Initialize and connect to the camera."""

    @abstractmethod
    def disconnect(self):
        """Release the camera and free resources."""

    @abstractmethod
    def capture_image(self, path):
        """Capture a full-resolution still image and save to path.

        Args:
            path: File path to save the image (e.g., .tif or .png).
        """

    @abstractmethod
    def get_frame(self):
        """Grab a single preview frame as a numpy array (BGR).

        Returns:
            numpy.ndarray or None if not available.
        """

    @abstractmethod
    def get_settings(self):
        """Return current camera settings as a dict."""

    @abstractmethod
    def set_settings(self, settings):
        """Apply camera settings from a dict.

        Args:
            settings: Dict of setting name -> value.
        """

    @abstractmethod
    def start_stream(self):
        """Start the camera preview stream for live viewing."""

    @abstractmethod
    def stop_stream(self):
        """Stop the camera preview stream."""

    @property
    @abstractmethod
    def is_connected(self):
        """Whether the camera is currently connected and ready."""

    @property
    @abstractmethod
    def is_streaming(self):
        """Whether the preview stream is currently running."""

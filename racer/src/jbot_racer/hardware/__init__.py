"""Hardware interfaces and their real implementations. The simulated camera is in `sim`."""

from jbot_racer.hardware.camera import Camera, CameraError
from jbot_racer.hardware.gst_camera import (
    GstCamera,
    GstCameraSettings,
    MultipartParser,
    open_gst_camera,
)
from jbot_racer.hardware.motor_hat import MotorHat, MotorHatWiring, open_motor_hat
from jbot_racer.hardware.motors import Motors
from jbot_racer.hardware.simulated import SimulatedMotors

__all__ = [
    "Camera",
    "CameraError",
    "GstCamera",
    "GstCameraSettings",
    "MotorHat",
    "MotorHatWiring",
    "Motors",
    "MultipartParser",
    "SimulatedMotors",
    "open_gst_camera",
    "open_motor_hat",
]

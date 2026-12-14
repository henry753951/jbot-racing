"""Laptop stand-ins for the robot's hardware. Needs Pillow, a dev dependency: only the cli's
`--sim` branch imports this."""

from jbot_racer.sim.camera import SimulatedCamera

__all__ = ["SimulatedCamera"]

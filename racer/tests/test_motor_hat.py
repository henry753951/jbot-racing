"""Register-level checks against upstream jetbot 0.4.3 on Adafruit_MotorHAT 1.4.0.

Channel numbers follow the upstream tables: motor 1 is PWM 8, IN2 9, IN1 10 with
Waveshare pins (ina 1, inb 0); motor 2 is PWM 13, IN2 12, IN1 11 with (2, 3).
"""

import pytest

from jbot_racer.hardware import MotorHat, MotorHatWiring, open_motor_hat

ADDRESS = 0x60
FULL = 4096


class FakeBus:
    def __init__(self) -> None:
        self.writes: list[tuple[int, int]] = []
        self.registers: dict[int, int] = {}
        self.closed = False

    def read_byte_data(self, i2c_addr: int, register: int) -> int:
        assert i2c_addr == ADDRESS
        return self.registers.get(register, 0)

    def write_byte_data(self, i2c_addr: int, register: int, value: int) -> None:
        assert i2c_addr == ADDRESS
        assert 0 <= value <= 0xFF
        self.writes.append((register, value))
        self.registers[register] = value

    def close(self) -> None:
        self.closed = True

    def channel(self, number: int) -> tuple[int, int]:
        """(on, off) counts of a PCA9685 channel."""
        base = 0x06 + 4 * number
        r = self.registers
        return r[base] | r[base + 1] << 8, r[base + 2] | r[base + 3] << 8


def pwm(channel: int, on: int, off: int) -> list[tuple[int, int]]:
    base = 0x06 + 4 * channel
    return [(base, on & 0xFF), (base + 1, on >> 8), (base + 2, off & 0xFF), (base + 3, off >> 8)]


def hat(wiring: MotorHatWiring | None = None) -> tuple[MotorHat, FakeBus]:
    bus = FakeBus()
    return MotorHat(bus, wiring or MotorHatWiring()), bus


def test_initialisation_matches_adafruit_pwm_driver_at_1600_hz() -> None:
    _, bus = hat()

    assert bus.writes == [
        (0xFA, 0),
        (0xFB, 0),
        (0xFC, 0),
        (0xFD, 0),
        (0x01, 0x04),
        (0x00, 0x01),
        (0x00, 0x01),
        (0x00, 0x11),
        (0xFE, 3),
        (0x00, 0x01),
        (0x00, 0x81),
    ]


def test_set_duty_writes_what_jetbot_set_motors_writes() -> None:
    motors, bus = hat()
    bus.writes.clear()

    motors.set_duty(0.5, -0.25)

    left_speed, right_speed = 127 * 16, 63 * 16
    assert bus.writes == [
        *pwm(8, 0, left_speed),
        *pwm(10, 0, FULL),
        *pwm(9, FULL, 0),
        *pwm(1, 0, left_speed),
        *pwm(0, 0, 0),
        *pwm(13, 0, right_speed),
        *pwm(12, 0, FULL),
        *pwm(11, FULL, 0),
        *pwm(2, 0, 0),
        *pwm(3, 0, right_speed),
    ]


def test_inverted_wheels_and_swapped_motors_flip_direction_per_wheel() -> None:
    wiring = MotorHatWiring(left_motor=2, right_motor=1, left_inverted=True)
    motors, bus = hat(wiring)

    motors.set_duty(1.0, 1.0)

    # Left on motor 2, inverted: backward at full speed.
    assert bus.channel(13) == (0, 255 * 16)
    assert (bus.channel(12), bus.channel(11)) == ((0, FULL), (FULL, 0))
    assert (bus.channel(2), bus.channel(3)) == ((0, 0), (0, 255 * 16))
    # Right on motor 1: forward.
    assert bus.channel(8) == (0, 255 * 16)
    assert (bus.channel(10), bus.channel(9)) == ((0, FULL), (FULL, 0))
    assert (bus.channel(1), bus.channel(0)) == ((0, 255 * 16), (0, 0))


def test_unchanged_wheels_are_not_rewritten_but_stop_always_writes() -> None:
    motors, bus = hat()
    motors.set_duty(0.3, 0.3)
    bus.writes.clear()

    motors.set_duty(0.3, 0.301)
    assert bus.writes == []

    motors.stop()
    motors.stop()
    assert len(bus.writes) == 2 * 2 * 5 * 4
    assert bus.channel(8) == bus.channel(13) == (0, 0)


def test_duty_outside_the_unit_range_is_refused() -> None:
    motors, bus = hat()
    bus.writes.clear()

    with pytest.raises(ValueError, match="outside"):
        motors.set_duty(1.2, 0.0)
    assert bus.writes == []


def test_close_releases_both_motors_and_the_bus() -> None:
    motors, bus = hat()
    motors.set_duty(0.5, 0.5)

    motors.close()

    for in1, in2, ina, inb in ((10, 9, 1, 0), (11, 12, 2, 3)):
        assert bus.channel(in1) == bus.channel(in2) == (0, FULL)
        assert bus.channel(ina) == bus.channel(inb) == (0, 0)
    assert bus.closed


def test_a_missing_bus_fails_to_open() -> None:
    with pytest.raises(FileNotFoundError, match="i2c-99"):
        open_motor_hat(MotorHatWiring(bus=99))

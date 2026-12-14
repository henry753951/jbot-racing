import math
import time
from dataclasses import dataclass
from types import TracebackType
from typing import Final, Protocol, Self

from smbus2 import SMBus

# PCA9685 registers and MODE1/MODE2 bits.
_MODE1: Final = 0x00
_MODE2: Final = 0x01
_PRESCALE: Final = 0xFE
_LED0_ON_L: Final = 0x06
_ALL_LED_ON_L: Final = 0xFA
_RESTART: Final = 0x80
_SLEEP: Final = 0x10
_ALLCALL: Final = 0x01
_OUTDRV: Final = 0x04
_OSCILLATOR_HZ: Final = 25_000_000
_PWM_HZ: Final = 1600
_FULL_ON: Final = 4096
_OSCILLATOR_SETTLE_S: Final = 0.005

# Motor number -> (PWM, IN2, IN1) channels: Adafruit_MotorHAT 1.4.0,
# Adafruit_MotorHAT_Motors.py, Adafruit_DCMotor.__init__.
_HAT_CHANNELS: Final = {1: (8, 9, 10), 2: (13, 12, 11), 3: (2, 3, 4), 4: (7, 6, 5)}


def _waveshare_channels(motor: int) -> tuple[int, int]:
    """(ina, inb) driven in addition by jetbot 0.4.3 jetbot/motor.py, Motor.__init__.

    Waveshare JetBot boards drive the H-bridge from these channels instead of the
    HAT pins; jetbot writes both sets so one image runs either board.
    """
    return (1, 0) if motor == 1 else (2, 3)


class I2CBus(Protocol):
    """The part of `smbus2.SMBus` the driver uses."""

    def read_byte_data(self, i2c_addr: int, register: int) -> int: ...

    def write_byte_data(self, i2c_addr: int, register: int, value: int) -> None: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class MotorHatWiring:
    """Where the motors are. Defaults are the stock JetBot as `jetbot.Robot()` drives it."""

    bus: int = 1
    address: int = 0x60
    left_motor: int = 1
    right_motor: int = 2
    left_inverted: bool = False
    right_inverted: bool = False


@dataclass(frozen=True)
class _Motor:
    pwm: int
    in1: int
    in2: int
    ina: int
    inb: int
    sign: int


class MotorHat:
    """`Motors` on the Adafruit-MotorHAT-compatible PCA9685 board of the NVIDIA JetBot.

    Writes the same registers in the same order as jetbot 0.4.3 `Robot.set_motors`
    (jetbot/motor.py on Adafruit_MotorHAT 1.4.0), so behaviour matches the course
    image on both Adafruit and Waveshare boards. Like jetbot, which only writes on
    a change of the motor value, a wheel whose 8-bit speed is unchanged is not
    rewritten. Raises OSError when the bus or the board does not answer.
    """

    def __init__(self, bus: I2CBus, wiring: MotorHatWiring) -> None:
        if wiring.left_motor == wiring.right_motor:
            raise ValueError("left and right must be different motors")
        self._bus = bus
        self._address = wiring.address
        self._left = _motor(wiring.left_motor, wiring.left_inverted)
        self._right = _motor(wiring.right_motor, wiring.right_inverted)
        self._written: dict[_Motor, int] = {}
        self._reset()
        self._set_frequency(_PWM_HZ)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def set_duty(self, left: float, right: float) -> None:
        for duty in (left, right):
            if not -1.0 <= duty <= 1.0:
                raise ValueError(f"duty {duty} is outside [-1, 1]")
        self._write(self._left, left)
        self._write(self._right, right)

    def stop(self) -> None:
        self._written.clear()
        self.set_duty(0.0, 0.0)

    def close(self) -> None:
        """Release both motors as jetbot does at exit, then close the bus."""
        try:
            for motor in (self._left, self._right):
                self._set_pin(motor.in1, on=False)
                self._set_pin(motor.in2, on=False)
                self._set_pwm(motor.ina, 0, 0)
                self._set_pwm(motor.inb, 0, 0)
        finally:
            self._written.clear()
            self._bus.close()

    def _write(self, motor: _Motor, duty: float) -> None:
        # jetbot/motor.py Motor._write_value with alpha = sign, beta = 0.
        mapped = int(255.0 * motor.sign * duty)
        if self._written.get(motor) == mapped:
            return
        self._written.pop(motor, None)
        speed = min(abs(mapped), 255)
        self._set_pwm(motor.pwm, 0, speed * 16)
        if mapped < 0:
            # Adafruit's FORWARD, which on the JetBot's wiring turns the wheel backward.
            self._set_pin(motor.in2, on=False)
            self._set_pin(motor.in1, on=True)
            self._set_pwm(motor.ina, 0, 0)
            self._set_pwm(motor.inb, 0, speed * 16)
        else:
            self._set_pin(motor.in1, on=False)
            self._set_pin(motor.in2, on=True)
            self._set_pwm(motor.ina, 0, speed * 16)
            self._set_pwm(motor.inb, 0, 0)
        self._written[motor] = mapped

    def _reset(self) -> None:
        # Adafruit_PWM_Servo_Driver.py, PWM.__init__.
        self._set_all_pwm(0, 0)
        self._write_register(_MODE2, _OUTDRV)
        self._write_register(_MODE1, _ALLCALL)
        time.sleep(_OSCILLATOR_SETTLE_S)
        mode1 = self._read_register(_MODE1) & ~_SLEEP
        self._write_register(_MODE1, mode1)
        time.sleep(_OSCILLATOR_SETTLE_S)

    def _set_frequency(self, hz: int) -> None:
        # Adafruit_PWM_Servo_Driver.py, PWM.setPWMFreq.
        prescale = math.floor(_OSCILLATOR_HZ / 4096 / hz - 1 + 0.5)
        old_mode = self._read_register(_MODE1)
        self._write_register(_MODE1, (old_mode & 0x7F) | _SLEEP)
        self._write_register(_PRESCALE, prescale)
        self._write_register(_MODE1, old_mode)
        time.sleep(_OSCILLATOR_SETTLE_S)
        self._write_register(_MODE1, old_mode | _RESTART)

    def _set_pin(self, channel: int, *, on: bool) -> None:
        # Adafruit_MotorHAT.setPin: full on or full off through bit 12 of ON/OFF.
        if on:
            self._set_pwm(channel, _FULL_ON, 0)
        else:
            self._set_pwm(channel, 0, _FULL_ON)

    def _set_pwm(self, channel: int, on: int, off: int) -> None:
        # Byte by byte as upstream: MODE1 auto-increment is never enabled, so a
        # block write would land every byte in the first register.
        base = _LED0_ON_L + 4 * channel
        self._write_register(base, on & 0xFF)
        self._write_register(base + 1, on >> 8)
        self._write_register(base + 2, off & 0xFF)
        self._write_register(base + 3, off >> 8)

    def _set_all_pwm(self, on: int, off: int) -> None:
        self._write_register(_ALL_LED_ON_L, on & 0xFF)
        self._write_register(_ALL_LED_ON_L + 1, on >> 8)
        self._write_register(_ALL_LED_ON_L + 2, off & 0xFF)
        self._write_register(_ALL_LED_ON_L + 3, off >> 8)

    def _write_register(self, register: int, value: int) -> None:
        self._bus.write_byte_data(self._address, register, value)

    def _read_register(self, register: int) -> int:
        return self._bus.read_byte_data(self._address, register)


def open_motor_hat(wiring: MotorHatWiring) -> MotorHat:
    """Open `/dev/i2c-<bus>` and initialise the board. Raises OSError if either fails."""
    bus = SMBus(wiring.bus)
    try:
        return MotorHat(bus, wiring)
    except BaseException:
        bus.close()
        raise


def _motor(number: int, inverted: bool) -> _Motor:
    if number not in _HAT_CHANNELS:
        raise ValueError(f"motor {number} does not exist; the HAT has motors 1 to 4")
    pwm, in2, in1 = _HAT_CHANNELS[number]
    ina, inb = _waveshare_channels(number)
    return _Motor(pwm=pwm, in1=in1, in2=in2, ina=ina, inb=inb, sign=-1 if inverted else 1)

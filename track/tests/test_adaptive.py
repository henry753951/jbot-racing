import pytest

from jbot_track.adaptive import CLEAN_S, FASTER, LOWEST, SLOWER, AdaptiveSpeed
from jbot_track.control import Command, Gains

DRIVING = Command(0.2, 0.2, 0.1)


def test_a_loss_slows_and_clean_driving_speeds_up_again() -> None:
    speed = AdaptiveSpeed()
    speed.lose()
    assert speed.gains(Gains(base=0.1)).base == pytest.approx(0.1 * SLOWER)
    for _ in range(4):
        speed.step(0.0, CLEAN_S / 4, DRIVING)
    assert speed.gains(Gains(base=0.1)).base == pytest.approx(0.1 * SLOWER * FASTER)


def test_standing_still_earns_nothing_and_losses_stop_at_the_floor() -> None:
    speed = AdaptiveSpeed()
    for _ in range(100):
        speed.step(0.0, 1.0, None)
    assert speed.factor == 1.0
    for _ in range(20):
        speed.lose()
    assert speed.factor == LOWEST

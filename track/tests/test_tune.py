from dataclasses import replace

import pytest

from jbot_track.control import Gains
from jbot_track.pilot import Summary
from jbot_track.tune import cost, neighbours


def summary(rms_lateral: float, losses: int, jitter: float) -> Summary:
    return Summary(
        seconds=8.0,
        losses=losses,
        frames=100,
        mean_quality=1.0,
        rms_lateral=rms_lateral,
        jitter=jitter,
        mean_drive=0.2,
        crossings=[],
    )


def test_a_loss_costs_more_than_a_wobbly_but_clean_run() -> None:
    assert cost(summary(0.4, 1, 0.1)) > cost(summary(0.6, 0, 0.3))


def test_neighbours_scale_one_gain() -> None:
    lower, higher = neighbours(Gains(steer=0.05), "steer")
    assert (lower.steer, higher.steer) == (pytest.approx(0.03), pytest.approx(0.075))
    assert replace(lower, steer=0.05) == replace(higher, steer=0.05) == Gains(steer=0.05)


def test_alpha_stays_a_weight() -> None:
    _, higher = neighbours(Gains(alpha=0.8), "alpha")
    assert higher.alpha == 1.0


def test_the_law_is_not_a_gain_to_scale() -> None:
    with pytest.raises(ValueError, match="law"):
        neighbours(Gains(), "law")

"""Coordinate search over the pilot's gains on the real track, one trial after another."""

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Final

from jbot_track.control import Gains
from jbot_track.pilot import Pilot, Summary

FACTORS: Final = (0.6, 1.5)
"""Each step tries a gain scaled by these, in order."""
TUNABLE: Final = (
    "base",
    "steer",
    "look",
    "slow",
    "smooth",
    "alpha",
    "unknown",
    "half_b",
    "accel",
    "rise",
)
# Lets the robot come to rest so a trial does not start with the last one's momentum.
_REST_S: Final = 0.4


@dataclass(frozen=True)
class Trial:
    gains: Gains
    cost: float
    summary: Summary


def cost(summary: Summary) -> float:
    """Lower is better: lateral error in marker sides, plus 0.4 per loss and 0.3 per unit
    of curvature jitter."""
    return summary.rms_lateral + 0.4 * summary.losses + 0.3 * summary.jitter


def neighbours(gains: Gains, name: str) -> list[Gains]:
    """`gains` with the gain `name` scaled by each of `FACTORS`; `alpha` stays at most 1.
    Raises ValueError for a name not in `TUNABLE`."""
    if name not in TUNABLE:
        raise ValueError(f"cannot tune {name!r}; one of {', '.join(TUNABLE)}")
    result: list[Gains] = []
    for factor in FACTORS:
        value: float = getattr(gains, name) * factor
        if name == "alpha":
            value = min(value, 1.0)
        result.append(replace(gains, **{name: value}))
    return result


async def tune(
    pilot: Pilot,
    start: Gains,
    names: Sequence[str],
    rounds: int,
    seconds: float,
    on_trial: Callable[[Trial], None],
) -> Trial:
    """Run `start`, then for each round and each gain in `names` try its neighbours, keeping
    the first that costs less than the best so far. Every trial is `seconds` long and goes to
    `on_trial` as it ends. Returns the best."""
    best = await _trial(pilot, start, seconds)
    on_trial(best)
    for _ in range(rounds):
        for name in names:
            for gains in neighbours(best.gains, name):
                trial = await _trial(pilot, gains, seconds)
                on_trial(trial)
                if trial.cost < best.cost:
                    best = trial
                    break
    return best


async def _trial(pilot: Pilot, gains: Gains, seconds: float) -> Trial:
    summary = (await pilot.run(gains, seconds)).summary()
    await asyncio.sleep(_REST_S)
    return Trial(gains, cost(summary), summary)

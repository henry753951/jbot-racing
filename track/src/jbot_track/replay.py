"""A recorded run as a video for debugging: what the camera saw, how the pilot voted, and
where the localizer put the robot on the poster.

Each video frame: the camera picture; the bird's-eye view with the voted arcs; the map with
the recent path and the robot; below, the map's curvature along the track (grey) against
the curvature the pilot voted at each place (red), so a turn taken harder than the road
shows as red outside grey.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import cv2
import numpy as np
from cv2.typing import MatLike
from numpy.typing import NDArray

from jbot_racing_wire import DriveRecord, FrameRecord, read_run
from jbot_track.control import Gains
from jbot_track.localize import Estimate, Localizer, wheel_motion
from jbot_track.perception import ArcVoter, Vote, draw_vote
from jbot_track.trackmap import TrackMap, load_poster
from jbot_track.wheels import H13

_HEIGHT: Final = 360
_STRIP: Final = 150
_KAPPA_RANGE: Final = 3.0
_TRAIL: Final = 90
_GOOD_FIT: Final = 1.6
_POOR_FIT: Final = 1.2


@dataclass(frozen=True)
class ReplayStep:
    t: float
    """Seconds since the run started."""
    picture: MatLike
    vote: Vote
    estimate: Estimate


def replay(run: Path, every: int = 1) -> Iterator[ReplayStep]:
    """Localize every frame of a recorded run, yielding each `every`-th."""
    track = load_poster()
    localizer = Localizer(track)
    gains = Gains()
    voter = ArcVoter(length=gains.look, unknown=gains.unknown, reach=gains.reach)
    drives: list[DriveRecord] = []
    started: float | None = None
    last_t: float | None = None
    count = 0
    for record in read_run(run):
        if isinstance(record, DriveRecord):
            drives.append(record)
            continue
        if not isinstance(record, FrameRecord):
            continue
        picture = cv2.imread(str(run / record.file))
        if picture is None:
            continue
        started = record.t if started is None else started
        forward, turn = (
            wheel_motion(drives, last_t, record.t, H13) if last_t is not None else (0, 0)
        )
        last_t = record.t
        vote = voter.vote(picture)
        estimate = localizer.step(picture, forward, turn, vote.start_line and vote.best_dash > 0.05)
        if count % every == 0:
            yield ReplayStep(record.t - started, picture, vote, estimate)
        count += 1


def write_video(run: Path, out: Path, every: int = 2, fps: float = 15.0) -> list[ReplayStep]:
    """Render `replay(run, every)` to an mp4 at `out`; returns the steps without pictures
    kept, for a summary."""
    track = load_poster()
    voter = ArcVoter(length=Gains().look, unknown=Gains().unknown, reach=Gains().reach)
    scale = _HEIGHT / track.picture.shape[0]
    base_map = cv2.resize(track.picture, None, fx=scale, fy=scale)
    # Over 0.3 marker sides: the centreline's own wobble from dash to dash is not a turn.
    curvature = track.curvature(track.s, ahead=0.3)
    writer: cv2.VideoWriter | None = None
    trail: list[Estimate] = []
    voted: list[tuple[float, float]] = []
    kept: list[ReplayStep] = []
    for step in replay(run, every):
        trail = [*trail[-_TRAIL:], step.estimate]
        voted.append((step.estimate.s, step.vote.curvature))
        top = np.hstack(
            [
                cv2.resize(step.picture, (_HEIGHT * 4 // 3, _HEIGHT)),
                _fit_height(draw_vote(step.picture, voter, step.vote)),
                _map_panel(base_map, scale, trail),
            ]
        )
        frame = np.vstack([top, _strip(top.shape[1], track, curvature, voted, step.estimate)])
        _label(frame, step)
        if writer is None:
            size = (frame.shape[1], frame.shape[0])
            writer = cv2.VideoWriter(str(out), cv2.VideoWriter.fourcc(*"mp4v"), fps, size)
        writer.write(frame)
        kept.append(ReplayStep(step.t, np.empty(0), step.vote, step.estimate))
    if writer is not None:
        writer.release()
    return kept


def _fit_height(picture: MatLike) -> MatLike:
    height, width = picture.shape[:2]
    return cv2.resize(picture, (round(width * _HEIGHT / height), _HEIGHT))


def _colour(fit: float) -> tuple[int, int, int]:
    if fit > _GOOD_FIT:
        return (0, 0, 255)
    return (0, 165, 255) if fit > _POOR_FIT else (255, 0, 255)


def _map_panel(base: MatLike, scale: float, trail: list[Estimate]) -> MatLike:
    panel = base.copy()
    for estimate in trail:
        cv2.circle(
            panel,
            (round(estimate.x * scale), round(estimate.y * scale)),
            2,
            _colour(estimate.fit),
            -1,
        )
    now = trail[-1]
    x, y = now.x * scale, now.y * scale
    tip = (round(x + 20 * np.cos(now.heading)), round(y + 20 * np.sin(now.heading)))
    cv2.circle(panel, (round(x), round(y)), 6, (255, 0, 0), -1)
    cv2.line(panel, (round(x), round(y)), tip, (255, 0, 0), 3)
    return panel


def _strip(
    width: int,
    track: TrackMap,
    curvature: NDArray[np.float64],
    voted: list[tuple[float, float]],
    now: Estimate,
) -> MatLike:
    strip = np.full((_STRIP, width, 3), 255, np.uint8)

    def at(s: float, kappa: float) -> tuple[int, int]:
        column = round(s / track.loop * (width - 1))
        row = round((0.5 - kappa / (2 * _KAPPA_RANGE)) * (_STRIP - 1))
        return column, int(np.clip(row, 0, _STRIP - 1))

    cv2.line(strip, at(0, 0), at(track.loop, 0), (200, 200, 200), 1)
    for s, kappa in zip(track.s[::4], curvature[::4], strict=True):
        cv2.circle(strip, at(float(s), float(kappa)), 1, (120, 120, 120), -1)
    for s, kappa in voted:
        cv2.circle(strip, at(s, kappa), 1, (0, 0, 220), -1)
    column = at(now.s, 0)[0]
    cv2.line(strip, (column, 0), (column, _STRIP - 1), (255, 0, 0), 1)
    cv2.putText(
        strip,
        "curvature along the track: map (grey), voted (red); right turn up",
        (6, 16),
        0,
        0.45,
        (0, 0, 0),
        1,
    )
    return strip


def _label(frame: MatLike, step: ReplayStep) -> None:
    e = step.estimate
    text = (
        f"t={step.t:5.1f}s  s={e.s:5.2f}  d={e.d:+.2f}  psi={np.degrees(e.psi):+4.0f}  "
        f"fit={e.fit:.2f}  k={step.vote.curvature:+.2f}{'  LINE' if step.vote.start_line else ''}"
    )
    cv2.rectangle(frame, (0, 0), (frame.shape[1], 32), (0, 0, 0), -1)
    cv2.putText(frame, text, (8, 22), 0, 0.6, (255, 255, 255), 1)

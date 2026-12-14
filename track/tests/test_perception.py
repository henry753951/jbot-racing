from collections.abc import Callable

import cv2
import numpy as np
import pytest
from cv2.typing import MatLike

from jbot_track.perception import (
    ArcVoter,
    dash_mask,
    draw_vote,
    green_mask,
    ground_cells,
    ground_view,
)
from jbot_track.pilot import LOST_QUALITY, NO_DASH

Frames = Callable[[str], MatLike]

# Where the ArUco marker beyond the U-turn lies in the ground view of island_deep.jpg.
MARKER_ROWS, MARKER_COLUMNS = slice(0, 50), slice(0, 61)
# The first row of checker squares in the ground view of start_line.jpg.
CHECKER_ROWS = slice(134, 170)


@pytest.fixture(scope="module")
def voter() -> ArcVoter:
    return ArcVoter(length=1.6, unknown=0.06)


def dark(image: MatLike) -> MatLike:
    return cv2.inRange(cv2.cvtColor(image, cv2.COLOR_BGR2HSV), (0, 0, 0), (180, 90, 85))


def test_dash_mask_keeps_dashes_and_drops_the_marker(frame: Frames) -> None:
    view = ground_view(frame("island_deep"))
    dashes = dash_mask(view)
    assert (dark(view)[MARKER_ROWS, MARKER_COLUMNS] > 0).sum() > 1000
    assert (dashes[MARKER_ROWS, MARKER_COLUMNS] > 0).sum() == 0
    assert (dashes > 0).sum() > 400


def test_dash_mask_drops_the_start_line_checker(frame: Frames) -> None:
    view = ground_view(frame("start_line"))
    dashes = dash_mask(view)
    assert (dark(view)[CHECKER_ROWS] > 0).sum() > 1500
    assert (dashes[CHECKER_ROWS] > 0).sum() == 0
    assert (dashes > 0).sum() > 300


def test_green_mask_finds_the_edge_bands(frame: Frames) -> None:
    mask = green_mask(frame("on_road"))
    assert 0.05 < (mask > 0).mean() < 0.5


@pytest.mark.parametrize("name", ["on_road", "start_line", "hairpin"])
def test_on_road_the_winner_follows_the_dashes(frame: Frames, voter: ArcVoter, name: str) -> None:
    vote = voter.vote(frame(name))
    assert vote.quality > LOST_QUALITY
    assert vote.best_dash > 0.3
    assert vote.lateral is not None
    assert abs(vote.lateral) < 1.0


def test_hairpin_turns_right(frame: Frames, voter: ArcVoter) -> None:
    assert voter.vote(frame("hairpin")).curvature > 1.0


@pytest.mark.parametrize("name", ["island_near", "island_deep"])
def test_island_has_no_dashes_under_the_winner(frame: Frames, voter: ArcVoter, name: str) -> None:
    # The island inside a U-turn is clear white between green, like road; only the missing
    # dashes tell the pilot it is the wrong corridor.
    vote = voter.vote(frame(name))
    assert vote.best_dash < NO_DASH


def test_smoothing_pulls_the_winner_towards_the_previous_curvature(
    frame: Frames, voter: ArcVoter
) -> None:
    image = frame("hairpin")
    free = voter.vote(image)
    held = voter.vote(image, previous=-2.0, smooth=1.0)
    assert held.curvature < free.curvature


def test_vote_refuses_other_picture_sizes(voter: ArcVoter) -> None:
    with pytest.raises(ValueError, match="320x240"):
        voter.vote(np.zeros((240, 320, 3), np.uint8))


def test_draw_vote_gives_the_birds_eye_view(frame: Frames, voter: ArcVoter) -> None:
    image = frame("on_road")
    assert draw_vote(image, voter, voter.vote(image)).shape == (180, 240, 3)


def test_a_wider_reach_takes_a_corner_no_sharper(frame: Frames) -> None:
    hairpin = frame("hairpin")
    tight = ArcVoter(2.0, 0.06, reach=0.35).vote(hairpin)
    wide = ArcVoter(2.0, 0.06, reach=0.6).vote(hairpin)
    assert wide.curvature > 0.5
    assert abs(wide.curvature) <= abs(tight.curvature)


def test_ground_cells_cover_the_view_and_find_the_road(
    frame: Callable[[str], MatLike],
) -> None:
    cells, wide, deep = ground_cells(frame("on_road"))
    assert (wide, deep) == (40, 30)
    assert len(cells) == wide * deep
    assert set(cells) <= set(".gd ")
    # The far row is all seen; the near corners lie outside the camera's view.
    assert " " not in cells[:wide]
    assert cells[-1] == " "
    assert "g" in cells
    assert "d" in cells

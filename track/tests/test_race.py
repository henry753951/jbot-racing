import json
from pathlib import Path

import pytest
from test_pilot import Frames, ScriptedRacer, jpeg

from jbot_track.control import Gains
from jbot_track.pilot import Pilot, Progress
from jbot_track.race import PRESETS_SHIPPED, PresetError, load_preset


def write_presets(tmp_path: Path, entries: list[dict[str, object]]) -> Path:
    file = tmp_path / "presets.json"
    file.write_text(json.dumps(entries))
    return file


def test_a_preset_changes_only_the_gains_it_names(tmp_path: Path) -> None:
    file = write_presets(tmp_path, [{"name": "slow", "mode": "follow", "gains": {"base": 0.1}}])
    preset = load_preset(file, "slow")
    assert preset.gains.base == 0.1
    assert preset.gains.steer == Gains().steer
    assert preset.course is None


def test_a_course_path_is_relative_to_the_presets_file(tmp_path: Path) -> None:
    file = write_presets(tmp_path, [{"name": "map", "mode": "course", "course": "c.json"}])
    assert load_preset(file, "map").course == tmp_path / "c.json"


def test_unknown_presets_and_gains_are_errors(tmp_path: Path) -> None:
    file = write_presets(tmp_path, [{"name": "odd", "gains": {"turbo": 1.0}}])
    with pytest.raises(PresetError, match="unknown gains"):
        load_preset(file, "odd")
    with pytest.raises(PresetError, match="no preset"):
        load_preset(file, "missing")


def test_the_shipped_presets_load() -> None:
    names = [entry["name"] for entry in json.loads(PRESETS_SHIPPED.read_text())]
    for name in names:
        load_preset(PRESETS_SHIPPED, name)


async def test_look_sees_the_start_line_without_driving(frame: Frames) -> None:
    racer = ScriptedRacer([jpeg(frame("start_line"))])
    async with Pilot(racer) as pilot:
        votes = pilot.look(Gains())
        _, _, line = await anext(votes)
        await votes.aclose()
    assert line
    assert racer.drives[:-1] == []


async def test_a_run_reports_progress_after_every_frame(frame: Frames) -> None:
    heard: list[Progress] = []

    async def progress(report: Progress) -> None:
        heard.append(report)

    racer = ScriptedRacer([jpeg(frame("on_road"))])
    async with Pilot(racer) as pilot:
        run = await pilot.run(Gains(), seconds=0.4, progress=progress)
    assert len(heard) == len(run.steps)
    assert heard[-1].losses == 0
    assert heard[0].t <= heard[-1].t

"""Exported durations are never negative and a forum post has a length of at least 1."""

from __future__ import annotations

import csv
from dataclasses import replace
import math
from unittest.mock import Mock, call

import pytest

from synthed.agents.persona import StudentPersona
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.engine_config import EngineConfig
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.state import SimulationState
from synthed.simulation.theories import GarrisonCoI


def _exported_rows(tmp_path, n_students, **config) -> list[dict[str, str]]:
    SynthEdPipeline(config=PipelineConfig(output_dir=str(tmp_path), **config)).run(
        n_students=n_students)
    with (tmp_path / "interactions.csv").open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _forum_post(duration_draw: float, length_draw: float):
    """Simulate one forum post with fixed draws; return the record and the draw source."""
    env = ODLEnvironment()
    engine = SimulationEngine(env)
    student = StudentPersona()
    # Only these two methods exist, so a draw through any other one raises.
    rng = Mock(spec=["random", "normal"])
    # Uniform draws: skip the forum read, then take the posting branch.
    rng.random.side_effect = [1.0, 0.0]
    # Normal draws, in order: quality noise, duration, post length.
    rng.normal.side_effect = [0.5, duration_draw, length_draw]
    engine.rng = rng
    course = next(c for c in env.courses if c.has_forum)

    records = engine._sim_forum_activity(student, SimulationState(student.id), course, 1.0, 3)

    assert [r.interaction_type for r in records] == ["forum_post"]
    cfg = engine.cfg
    # The duration and the length are each drawn once, with the configured parameters.
    assert rng.normal.call_args_list[1:] == [
        call(cfg._FORUM_POST_DURATION_MEAN, cfg._FORUM_POST_DURATION_STD),
        call(cfg._FORUM_POST_LENGTH_MEAN, cfg._FORUM_POST_LENGTH_STD),
    ]
    assert rng.normal.call_count == 3 and rng.random.call_count == 2
    return records[0]


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_default_run_exports_no_impossible_duration_or_post_length(tmp_path, seed):
    rows = _exported_rows(tmp_path, 200, seed=seed)
    posts = [row for row in rows if row["interaction_type"] == "forum_post"]

    assert posts
    # Blank where no duration is simulated: submissions and exams.
    durations = [row["duration_minutes"] for row in rows if row["duration_minutes"] != ""]
    assert len(durations) == sum(
        row["interaction_type"] not in ("assignment_submit", "exam") for row in rows
    )
    assert [value for value in durations if float(value) < 0] == []
    assert [row["post_length"] for row in posts if int(row["post_length"]) < 1] == []


@pytest.mark.parametrize("seed", [42, 7, 123])
def test_wide_draws_stay_inside_the_valid_limits(tmp_path, seed):
    wide = replace(
        EngineConfig(), _FORUM_POST_DURATION_STD=500.0, _FORUM_POST_LENGTH_STD=5000.0,
        _LIVE_DURATION_STD=500.0,
    )

    rows = _exported_rows(tmp_path, 100, seed=seed, engine_config=wide)

    for kind in ("forum_post", "live_session"):
        durations = [float(r["duration_minutes"]) for r in rows if r["interaction_type"] == kind]
        # The limit is reached, and draws above it are kept.
        assert min(durations) == 0.0 and max(durations) > 0.0, kind
    lengths = [int(r["post_length"]) for r in rows if r["interaction_type"] == "forum_post"]
    assert min(lengths) == 1 and max(lengths) > 1
    assert not any(row["duration_minutes"].startswith("-") for row in rows)


@pytest.mark.parametrize(
    ("draw", "expected"),
    [(-3.3, 0.0), (-0.04, 0.0), (-0.0, 0.0), (0.0, 0.0), (0.04, 0.0), (12.34, 12.3),
     (600.04, 600.0), (float("-inf"), 0.0), (float("inf"), float("inf"))],
)
def test_forum_post_duration_is_limited_without_another_draw(draw, expected):
    record = _forum_post(duration_draw=draw, length_draw=80.0)

    assert record.duration_minutes == expected
    # A value written as "-0.0" would still read as negative in the CSV.
    assert str(record.duration_minutes) == str(expected)


@pytest.mark.parametrize(
    ("draw", "expected"),
    [(-16.4, 1), (-0.9, 1), (0.9, 1), (1.9, 1), (80.6, 80), (5000.7, 5000)],
)
def test_forum_post_length_is_limited_without_another_draw(draw, expected):
    record = _forum_post(duration_draw=15.0, length_draw=draw)

    assert record.metadata["post_length"] == expected


@pytest.mark.parametrize(
    ("draw", "expected"),
    [(-4.2, 0.0), (-0.04, 0.0), (55.26, 55.3), (600.04, 600.0), (float("nan"), float("nan"))],
)
def test_live_session_duration_is_limited_without_another_draw(draw, expected):
    env = ODLEnvironment()
    engine = SimulationEngine(env)
    student = StudentPersona(time_management=1.0, employment_intensity=0.0)
    rng = Mock(spec=["random", "normal"])
    # One value each: a second draw raises instead of repeating the first.
    rng.random.side_effect = [0.0]
    rng.normal.side_effect = [draw]
    engine.rng = rng
    course = next(c for c in env.courses if c.has_live_sessions)

    records = engine._sim_live_session(student, SimulationState(student.id), course, 1.0, 3)

    assert [r.interaction_type for r in records] == ["live_session"]
    assert str(records[0].duration_minutes) == str(expected)
    assert rng.normal.call_args_list == [
        call(engine.cfg._LIVE_DURATION_MEAN, engine.cfg._LIVE_DURATION_STD)]
    assert rng.random.call_count == 1


def test_a_draw_that_is_not_a_number_is_not_turned_into_a_valid_duration():
    record = _forum_post(duration_draw=float("nan"), length_draw=80.0)

    assert math.isnan(record.duration_minutes)


def test_a_post_at_the_length_limit_is_not_a_deep_post():
    """With the default threshold a post at the length limit earns no deep-post credit.

    A week with a forum post has no decay either, so the presence stays as it was.
    """
    record = _forum_post(duration_draw=15.0, length_draw=-16.4)
    student = StudentPersona()
    state = SimulationState(student.id)
    before = state.coi_state.cognitive_presence

    GarrisonCoI().update_presences(student, state, 3, [record], [])

    assert record.metadata["post_length"] == 1
    assert state.coi_state.cognitive_presence == pytest.approx(before)

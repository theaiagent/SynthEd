"""EngineConfig: frozen dataclass holding all SimulationEngine constants.

Mirrors the class-level ``_UPPERCASE`` constants formerly defined in
``engine.py``.  Frozen — use ``dataclasses.replace()`` for overrides.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, fields
from numbers import Integral

from ..utils.validation import is_finite_number

# A probability, a retained fraction and the weekly loss of a tie strength in [0, 1]
_UNIT_INTERVAL_FIELDS = frozenset({
    "_EXAM_TAKE_HIGH_ENG_PROB", "_LIVE_EMPLOYED_PENALTY", "_NETWORK_DECAY_RATE",
})
# Scale of prior_gpa, which _GPA_SCALE also divides
_PRIOR_GPA_SCALE = 4.0


def engine_field_range(name: str) -> tuple[float, float]:
    """Smallest and largest value that ``EngineConfig`` accepts for one field."""
    if name == "_MISSED_IMPACT":  # emotional weight of an event, negative by default
        return -math.inf, math.inf
    if name == "_GPA_SCALE":
        return _PRIOR_GPA_SCALE, _PRIOR_GPA_SCALE
    return 0.0, 1.0 if name in _UNIT_INTERVAL_FIELDS else math.inf


def check_engine_field(name: str, value: object) -> None:
    """Raise ValueError unless value is a finite number in the range of the field."""
    if not is_finite_number(value):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    lowest, highest = engine_field_range(name)
    if lowest <= value <= highest:
        return
    if name == "_GPA_SCALE":
        raise ValueError(f"{name} must be {_PRIOR_GPA_SCALE}, the scale of prior_gpa, got {value!r}")
    if highest == math.inf:
        raise ValueError(f"{name} must be non-negative, got {value!r}")
    raise ValueError(f"{name} must be between {lowest} and {highest}, got {value!r}")


@dataclass(frozen=True)
class EngineConfig:
    """Simulation engine tuning constants.  Frozen: use dataclasses.replace()."""

    # ── LMS login generation ──
    _LOGIN_ENG_MULTIPLIER: float = 5.0
    _LOGIN_LITERACY_FLOOR: float = 0.5
    _LOGIN_LITERACY_SCALE: float = 0.5
    _LOGIN_DURATION_MEAN_FACTOR: float = 25.0
    _LOGIN_DURATION_STD: float = 12.0
    _LOGIN_DURATION_MIN: float = 5.0

    # ── Forum activity ──
    _FORUM_READ_ENG_FACTOR: float = 0.7
    _FORUM_READ_LITERACY_FLOOR: float = 0.5
    _FORUM_READ_LITERACY_SCALE: float = 0.5
    _FORUM_READ_EXP_MEAN: float = 10.0
    _FORUM_POST_ENG_FACTOR: float = 0.25
    _FORUM_POST_EXTRA_FLOOR: float = 0.4
    _FORUM_POST_EXTRA_WEIGHT: float = 0.3
    _FORUM_POST_SOCIAL_WEIGHT: float = 0.3
    _FORUM_POST_DURATION_MEAN: float = 15.0
    _FORUM_POST_DURATION_STD: float = 5.0
    _FORUM_POST_LENGTH_MEAN: float = 80.0
    _FORUM_POST_LENGTH_STD: float = 30.0

    # ── Assignment submission & quality ──
    _ASSIGN_SUBMIT_REG_WEIGHT: float = 0.3
    _ASSIGN_SUBMIT_TIME_WEIGHT: float = 0.2
    _ASSIGN_SUBMIT_CONSC_WEIGHT: float = 0.2
    _ASSIGN_SUBMIT_BASE: float = 0.3
    _ASSIGN_GPA_WEIGHT: float = 0.25
    _ASSIGN_ENG_WEIGHT: float = 0.25
    _ASSIGN_EFFICACY_WEIGHT: float = 0.20
    _ASSIGN_READING_WEIGHT: float = 0.15
    _ASSIGN_NOISE_WEIGHT: float = 0.15
    _ASSIGN_NOISE_STD: float = 0.15
    # Also divides prior_gpa, which is always on 0-4, so no other value is accepted
    _GPA_SCALE: float = 4.0
    _MISSED_IMPACT: float = -0.3

    # ── Live sessions ──
    _LIVE_ENG_FACTOR: float = 0.5
    # Fraction of the attendance probability kept at full employment: a larger value
    # weakens the penalty
    _LIVE_EMPLOYED_PENALTY: float = 0.4
    _LIVE_DURATION_MEAN: float = 55.0
    _LIVE_DURATION_STD: float = 10.0

    # ── Exams ──
    _EXAM_TAKE_HIGH_ENG_PROB: float = 0.95
    _EXAM_TAKE_ENG_THRESHOLD: float = 0.3
    _EXAM_TAKE_LOW_MULTIPLIER: float = 2.5
    _EXAM_GPA_WEIGHT: float = 0.20
    _EXAM_ENG_WEIGHT: float = 0.20
    _EXAM_EFFICACY_WEIGHT: float = 0.20
    _EXAM_REG_WEIGHT: float = 0.15
    _EXAM_READING_WEIGHT: float = 0.10
    _EXAM_NOISE_WEIGHT: float = 0.15
    _EXAM_NOISE_STD: float = 0.18

    # ── Engagement update ──
    _DECAY_DAMPING_FACTOR: float = 0.5
    _TINTO_ACADEMIC_WEIGHT: float = 0.06
    _TINTO_SOCIAL_WEIGHT: float = 0.02
    _TINTO_DECAY_BASE: float = 0.05
    _MOTIVATION_INTRINSIC_BOOST: float = 0.02
    _MOTIVATION_AMOTIVATION_PENALTY: float = 0.025
    _TD_EFFECT_FACTOR: float = 0.03
    _COI_SOCIAL_WEIGHT: float = 0.01
    _COI_COGNITIVE_WEIGHT: float = 0.02
    _COI_TEACHING_WEIGHT: float = 0.01
    # Weighted default presences of a new student (0.3, 0.4, 0.5 with the three weights
    # above), so that the CoI term leaves a new student's engagement unchanged. With
    # another teaching_presence_baseline a new student gets a constant weekly term of
    # _COI_TEACHING_WEIGHT x (baseline - 0.5): the baseline keeps its effect. A model choice.
    _COI_BASELINE_OFFSET: float = 0.016
    _HIGH_QUALITY_THRESHOLD: float = 0.7
    _HIGH_QUALITY_BOOST: float = 0.025
    _LOW_QUALITY_THRESHOLD: float = 0.3
    _LOW_QUALITY_PENALTY: float = 0.035
    _MISSED_STREAK_PENALTY: float = 0.04
    _MISSED_STREAK_CAP: int = 3
    _NEUROTICISM_EXAM_FACTOR: float = 0.04
    _CB_FEEDBACK_FACTOR: float = 0.02
    _ENGAGEMENT_CLIP_LO: float = 0.01
    _ENGAGEMENT_CLIP_HI: float = 0.99

    # ── Institutional quality effect on grades ──
    _INST_QUALITY_SCALE_LOW: float = 0.7
    _INST_QUALITY_SCALE_HIGH: float = 1.3

    # ── Social network ──
    _NETWORK_DECAY_RATE: float = 0.02
    _COI_DEGREE_FACTOR: float = 0.005
    _COI_DEGREE_CAP: float = 0.03

    def __post_init__(self) -> None:
        for f in fields(self):
            check_engine_field(f.name, getattr(self, f.name))
        # Ordering constraints
        if self._ENGAGEMENT_CLIP_LO >= self._ENGAGEMENT_CLIP_HI:
            raise ValueError(
                f"_ENGAGEMENT_CLIP_LO ({self._ENGAGEMENT_CLIP_LO}) must be < "
                f"_ENGAGEMENT_CLIP_HI ({self._ENGAGEMENT_CLIP_HI})"
            )
        if self._LOW_QUALITY_THRESHOLD >= self._HIGH_QUALITY_THRESHOLD:
            raise ValueError(
                f"_LOW_QUALITY_THRESHOLD ({self._LOW_QUALITY_THRESHOLD}) must be < "
                f"_HIGH_QUALITY_THRESHOLD ({self._HIGH_QUALITY_THRESHOLD})"
            )
        if self._INST_QUALITY_SCALE_LOW >= self._INST_QUALITY_SCALE_HIGH:
            raise ValueError(
                f"_INST_QUALITY_SCALE_LOW ({self._INST_QUALITY_SCALE_LOW}) must be < "
                f"_INST_QUALITY_SCALE_HIGH ({self._INST_QUALITY_SCALE_HIGH})"
            )
        if not isinstance(self._MISSED_STREAK_CAP, Integral) or self._MISSED_STREAK_CAP < 1:
            raise ValueError(f"_MISSED_STREAK_CAP must be a positive integer, got {self._MISSED_STREAK_CAP}")
        # Weight sum constraints (assignment quality)
        _assign_sum = (self._ASSIGN_GPA_WEIGHT + self._ASSIGN_ENG_WEIGHT
                       + self._ASSIGN_EFFICACY_WEIGHT + self._ASSIGN_READING_WEIGHT
                       + self._ASSIGN_NOISE_WEIGHT)
        if not math.isclose(_assign_sum, 1.0, rel_tol=1e-9):
            raise ValueError(f"Assignment quality weights must sum to 1.0, got {_assign_sum}")
        _exam_sum = (self._EXAM_GPA_WEIGHT + self._EXAM_ENG_WEIGHT
                     + self._EXAM_EFFICACY_WEIGHT + self._EXAM_REG_WEIGHT
                     + self._EXAM_READING_WEIGHT + self._EXAM_NOISE_WEIGHT)
        if not math.isclose(_exam_sum, 1.0, rel_tol=1e-9):
            raise ValueError(f"Exam quality weights must sum to 1.0, got {_exam_sum}")
        # Submit probability cap
        _submit_sum = (self._ASSIGN_SUBMIT_BASE + self._ASSIGN_SUBMIT_REG_WEIGHT
                       + self._ASSIGN_SUBMIT_TIME_WEIGHT + self._ASSIGN_SUBMIT_CONSC_WEIGHT)
        if _submit_sum > 1.0 + 1e-9:
            raise ValueError(f"Assignment submit weights must be <= 1.0, got {_submit_sum}")
        # Positive noise STD
        if self._ASSIGN_NOISE_STD <= 0:
            raise ValueError(f"_ASSIGN_NOISE_STD must be > 0, got {self._ASSIGN_NOISE_STD}")
        if self._EXAM_NOISE_STD <= 0:
            raise ValueError(f"_EXAM_NOISE_STD must be > 0, got {self._EXAM_NOISE_STD}")

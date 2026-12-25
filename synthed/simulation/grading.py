"""Configurable grading system for ODL simulation.

Provides :class:`GradingConfig` (frozen dataclass) for institution-level
grading policy, scale conversion, and outcome classification utilities.
Courses are graded with these helpers in :mod:`.course_grading`.
"""
from __future__ import annotations

import enum
import logging
import math
from dataclasses import dataclass, field

import numpy as np

from ..utils.validation import validate_unit_interval

logger = logging.getLogger(__name__)

_VALID_COMPONENT_KEYS = frozenset({"exam", "assignment", "forum"})
_VALID_HURDLE_KEYS = frozenset({"midterm", "final"})
_VALID_DISTRIBUTIONS = frozenset({"beta", "normal", "uniform"})
_VALID_ASSESSMENT_MODES = frozenset({"mixed", "exam_only", "continuous"})
_VALID_GRADING_METHODS = frozenset({"absolute", "relative"})
_VALID_MISSING_POLICIES = frozenset({"zero", "redistribute"})


class GradingScale(enum.Enum):
    """Supported output scales."""
    SCALE_100 = 100
    SCALE_4 = 4


# Piecewise-linear GPA conversion (OULAD/WES-grounded)
_GPA_BREAKPOINTS: tuple[tuple[float, float], ...] = (
    (0.00, 0.0),
    (0.40, 1.0),
    (0.55, 2.0),
    (0.70, 3.0),
    (0.85, 3.7),
    (1.00, 4.0),
)


# Relative grading: (lowest class mean, t-score to pass, t-score for distinction),
# all on a 0-100 scale. The numbers are the limits for the letter grades CC and AA
# in two published relative-grading rules, which agree on these numbers:
# - Ataturk University Open Education Faculty, implementation principles of the
#   relative grading system, Table 1:
#   https://ataaof.edu.tr/file/bagil_degerlendirme_sistemi_uygulama_esaslari.pdf
# - Yozgat Bozok University, directive on course success assessment, Tables 1-2:
#   https://bozok.edu.tr/Dosya/1f7fafa1-3.pdf
# Modelling assumptions of this package, not of the sources: CC stands for Pass, AA
# for Distinction, and the class mean is read on the floor-adjusted grade scale.
# The raw-score limits in the same rules (such as a minimum final) are not applied.
_DEFAULT_RELATIVE_CUTOFFS: tuple[tuple[float, float, float], ...] = (
    (80.0, 37.0, 57.0),
    (70.0, 39.0, 59.0),
    (62.5, 41.0, 61.0),
    (57.5, 43.0, 63.0),
    (52.5, 45.0, 65.0),
    (47.5, 47.0, 67.0),
    (42.5, 49.0, 69.0),
    (0.0, 51.0, 71.0),
)
# Both comparisons are inclusive, and float rounding must not miss an exact tie:
# 0.575 * 100 is 57.49999999999999, and a t-score of 45 can come out just below it.
_CUTOFF_TOLERANCE = 1e-9


def _checked_cutoff_table(table: object) -> tuple[tuple[float, float, float], ...]:
    """Return the relative cut-off table as nested tuples, or raise ValueError."""
    if not isinstance(table, (list, tuple)) or not all(isinstance(r, (list, tuple)) for r in table):
        raise ValueError(f"relative_cutoff_table must be a sequence of rows, got {table!r}")
    rows = tuple(tuple(row) for row in table)
    if not rows:
        raise ValueError("relative_cutoff_table needs at least one row")
    for row in rows:
        if len(row) != 3 or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in row):
            raise ValueError(f"relative_cutoff_table rows need three numbers, got {row!r}")
        if not all(math.isfinite(v) for v in row):
            raise ValueError(f"relative_cutoff_table values must be finite, got {row!r}")
        lowest_mean, pass_t, distinction_t = row
        if not 0 <= lowest_mean <= 100:
            raise ValueError(f"relative_cutoff_table class mean {lowest_mean} outside [0, 100]")
        if not 0 <= pass_t < distinction_t <= 100:
            raise ValueError(
                f"relative_cutoff_table needs 0 <= pass < distinction <= 100, got {row!r}"
            )
    means = [row[0] for row in rows]
    if any(upper <= lower for upper, lower in zip(means, means[1:])):
        raise ValueError("relative_cutoff_table class means must be strictly descending")
    if means[-1] != 0:
        raise ValueError("relative_cutoff_table: the last row must start at 0")
    return tuple(tuple(float(v) for v in row) for row in rows)


@dataclass(frozen=True)
class GradingConfig:
    """Institution-level grading policy. Frozen: use dataclasses.replace().

    ``component_pass_thresholds`` takes only the keys ``"midterm"`` and ``"final"``.
    Hurdle and eligibility thresholds are in [0, 1] and are compared with floor-adjusted
    scores. A threshold at or below ``grade_floor`` is met by any enrollment that has a
    score for that component; one without a score still fails.

    ``pass_threshold`` and ``distinction_threshold`` are floor-adjusted grades in
    [0, 1], and ``pass_threshold`` must be above ``grade_floor``, which every graded
    enrollment reaches. Relative grading compares t-scores (0-100) with ``relative_cutoff_table``
    instead and uses the two thresholds only where it falls back to absolute grading.
    """

    scale: GradingScale = GradingScale.SCALE_100  # Reported label; only compute_grade() converts to it, simulated grades do not
    assessment_mode: str = "mixed"
    midterm_weight: float = 0.40  # Applied in "mixed" mode only
    final_weight: float = 0.60    # Applied in "mixed" mode only
    midterm_components: dict[str, float] = field(
        default_factory=lambda: {"exam": 0.50, "assignment": 0.30, "forum": 0.20}
    )
    distribution: str = "beta"  # Used by sample_base_quality() (not called by engine)
    dist_alpha: float = 5.0     # Used by sample_base_quality() (not called by engine)
    dist_beta: float = 3.0      # Used by sample_base_quality() (not called by engine)
    grading_method: str = "absolute"
    grade_floor: float = 0.45
    pass_threshold: float = 0.64
    distinction_threshold: float = 0.73
    dual_hurdle: bool = False
    component_pass_thresholds: dict[str, float] = field(default_factory=dict)
    exam_eligibility_threshold: float | None = None
    late_penalty: float = 0.05
    noise_std: float = 0.05  # Used by compute_grade() only (not called by engine)
    missing_policy: str = "zero"
    # Rows of (lowest class mean, t-score to pass, t-score for distinction) on 0-100
    # scales, highest class mean first and the last row at 0. Relative grading only.
    relative_cutoff_table: tuple[tuple[float, float, float], ...] = _DEFAULT_RELATIVE_CUTOFFS

    def __post_init__(self) -> None:
        # Weight sum
        total = self.midterm_weight + self.final_weight
        if not math.isclose(total, 1.0, abs_tol=1e-6):
            raise ValueError(f"midterm_weight + final_weight must sum to 1.0, got {total}")
        # Component sum
        if not self.midterm_components and self._reads_coursework():
            raise ValueError(
                "midterm_components may be empty only in 'exam_only' mode without an "
                "eligibility threshold or a midterm hurdle: nothing else can replace coursework"
            )
        for name, weight in self.midterm_components.items():
            validate_unit_interval(weight, f"midterm_components[{name!r}]")
        comp_total = sum(self.midterm_components.values())
        if self.midterm_components and not math.isclose(comp_total, 1.0, abs_tol=1e-6):
            raise ValueError(f"midterm_components must sum to 1.0, got {comp_total}")
        invalid = set(self.midterm_components) - _VALID_COMPONENT_KEYS
        if invalid:
            raise ValueError(f"Invalid midterm_components keys: {invalid}. Valid: {_VALID_COMPONENT_KEYS}")
        # Threshold ordering
        if self.distinction_threshold <= self.pass_threshold:
            raise ValueError(
                f"distinction_threshold ({self.distinction_threshold}) must be > "
                f"pass_threshold ({self.pass_threshold})"
            )
        # Numeric ranges
        for name, val, lo, hi in [
            ("grade_floor", self.grade_floor, 0.0, 1.0),
            ("pass_threshold", self.pass_threshold, 0.0, 1.0),
            ("distinction_threshold", self.distinction_threshold, 0.0, 1.0),
            ("noise_std", self.noise_std, 0.0, 1.0),
            ("late_penalty", self.late_penalty, 0.0, 1.0),
            ("midterm_weight", self.midterm_weight, 0.0, 1.0),
            ("final_weight", self.final_weight, 0.0, 1.0),
        ]:
            if not lo <= val <= hi:
                raise ValueError(f"{name}={val} outside [{lo}, {hi}]")
        if self.pass_threshold <= self.grade_floor:
            raise ValueError(
                f"pass_threshold ({self.pass_threshold}) must be > grade_floor "
                f"({self.grade_floor}): every graded enrollment reaches the floor"
            )
        # Hurdle and eligibility thresholds
        unknown = sorted(set(self.component_pass_thresholds) - _VALID_HURDLE_KEYS, key=repr)
        if unknown:
            raise ValueError(
                f"component_pass_thresholds has unknown keys {unknown}; "
                f"use {sorted(_VALID_HURDLE_KEYS)}"
            )
        for name, threshold in self.component_pass_thresholds.items():
            validate_unit_interval(threshold, f"component_pass_thresholds[{name!r}]")
        if self.exam_eligibility_threshold is not None:
            validate_unit_interval(self.exam_eligibility_threshold, "exam_eligibility_threshold")
        # Distribution validation
        if self.distribution not in _VALID_DISTRIBUTIONS:
            raise ValueError(f"Unsupported distribution: '{self.distribution}'. Use: {_VALID_DISTRIBUTIONS}")
        if self.distribution == "uniform" and self.dist_alpha >= self.dist_beta:
            raise ValueError(f"Uniform requires dist_alpha < dist_beta, got {self.dist_alpha} >= {self.dist_beta}")
        # Mode validation
        if self.assessment_mode not in _VALID_ASSESSMENT_MODES:
            raise ValueError(f"Invalid assessment_mode: '{self.assessment_mode}'")
        if self.missing_policy not in _VALID_MISSING_POLICIES:
            raise ValueError(f"Invalid missing_policy: '{self.missing_policy}'")
        if self.grading_method not in _VALID_GRADING_METHODS:
            raise ValueError(f"Invalid grading_method: '{self.grading_method}'")
        # Dual-hurdle consistency
        if self.dual_hurdle and not self.component_pass_thresholds:
            raise ValueError("dual_hurdle=True requires at least one entry in component_pass_thresholds")
        object.__setattr__(
            self, "relative_cutoff_table", _checked_cutoff_table(self.relative_cutoff_table),
        )
        # Defensive copy of mutable dicts
        object.__setattr__(self, "midterm_components", dict(self.midterm_components))
        object.__setattr__(self, "component_pass_thresholds", dict(self.component_pass_thresholds))

    def _reads_coursework(self) -> bool:
        """Whether a grade or a requirement depends on the coursework components."""
        return (
            self.assessment_mode != "exam_only"
            or self.exam_eligibility_threshold is not None
            or (self.dual_hurdle and "midterm" in self.component_pass_thresholds)
        )


def piecewise_gpa(quality: float) -> float:
    """Convert 0-1 quality to 0-4.0 GPA using OULAD/WES-grounded breakpoints."""
    quality = float(np.clip(quality, 0.0, 1.0))
    for i in range(1, len(_GPA_BREAKPOINTS)):
        q_lo, g_lo = _GPA_BREAKPOINTS[i - 1]
        q_hi, g_hi = _GPA_BREAKPOINTS[i]
        if quality <= q_hi:
            frac = (quality - q_lo) / (q_hi - q_lo) if q_hi > q_lo else 0.0
            return g_lo + frac * (g_hi - g_lo)
    return _GPA_BREAKPOINTS[-1][1]


def convert_scale(quality: float, scale: GradingScale) -> float:
    """Convert 0-1 quality to output scale."""
    if scale == GradingScale.SCALE_4:
        return piecewise_gpa(quality)
    return quality * scale.value


def classify_outcome(quality: float, config: GradingConfig) -> str:
    """Classify a 0-1 quality into Distinction/Pass/Fail."""
    if quality >= config.distinction_threshold:
        return "Distinction"
    if quality >= config.pass_threshold:
        return "Pass"
    return "Fail"


def relative_cutoffs(config: GradingConfig, class_mean: float) -> tuple[float, float]:
    """Return the (pass, distinction) t-scores for a class.

    ``class_mean`` is the mean floor-adjusted grade of the cohort in [0, 1].
    """
    if not math.isfinite(class_mean):
        raise ValueError(f"class mean must be finite, got {class_mean!r}")
    mean_100 = class_mean * 100.0 + _CUTOFF_TOLERANCE
    for lowest_mean, pass_t, distinction_t in config.relative_cutoff_table:
        if mean_100 >= lowest_mean:
            break
    return pass_t, distinction_t


def classify_t_score(t_score: float, cutoffs: tuple[float, float]) -> str:
    """Classify a t-score (0-100) against (pass, distinction) cut-offs, both inclusive."""
    pass_t, distinction_t = cutoffs
    if t_score >= distinction_t - _CUTOFF_TOLERANCE:
        return "Distinction"
    return "Pass" if t_score >= pass_t - _CUTOFF_TOLERANCE else "Fail"


def compute_grade(
    quality: float,
    config: GradingConfig,
    rng: np.random.Generator | None = None,
) -> float:
    """Apply grade floor, measurement noise, and scale conversion.

    Note: Not called by SimulationEngine. The engine applies grade_floor
    in _record_graded_item and in course_grading separately. Available for
    external use.
    """
    graded = config.grade_floor + (1.0 - config.grade_floor) * quality
    if rng is not None and config.noise_std > 0:
        graded += rng.normal(0.0, config.noise_std)
    graded = float(np.clip(graded, 0.0, 1.0))
    return convert_scale(graded, config.scale)


def sample_base_quality(config: GradingConfig, rng: np.random.Generator) -> float:
    """Sample base quality from institution's grade distribution.

    Note: Not called by SimulationEngine. The engine computes quality
    directly from persona traits. Available for external use and future versions.
    """
    if config.distribution == "beta":
        raw = rng.beta(config.dist_alpha, config.dist_beta)
    elif config.distribution == "normal":
        raw = rng.normal(config.dist_alpha, config.dist_beta)
    elif config.distribution == "uniform":
        raw = rng.uniform(config.dist_alpha, config.dist_beta)
    else:
        raise ValueError(f"Unsupported distribution: '{config.distribution}'")
    return float(np.clip(raw, 0.0, 1.0))


_MIN_T_SCORE_N = 30


def apply_relative_grading(raw_scores: list[float], *, cohort: str = "all students") -> list[float]:
    """Apply t-score standardization (T = 50 + 10 * (X - mu) / sigma).

    Returns 50.0 for single-student, identical-score, or n<2 cases.
    Warns if n < 30, naming the ``cohort``.

    Used by engine when grading_method='relative'.
    """
    if len(raw_scores) < 2:
        return [50.0] * len(raw_scores)
    if not all(math.isfinite(s) for s in raw_scores):
        raise ValueError("apply_relative_grading received non-finite score(s)")
    arr = np.array(raw_scores, dtype=float)
    std = float(np.std(arr, ddof=0))  # population std (cohort IS the population)
    if std < 1e-9:
        return [50.0] * len(raw_scores)
    if len(raw_scores) < _MIN_T_SCORE_N:
        logger.warning("T-score with n=%d < %d (%s): results may be unstable",
                       len(raw_scores), _MIN_T_SCORE_N, cohort)
    mean = float(np.mean(arr))
    t_scores = 50.0 + 10.0 * (arr - mean) / std
    return [float(np.clip(s, 0.0, 100.0)) for s in t_scores]


def normalize_t_scores(t_scores: list[float]) -> list[float]:
    """Convert t-scores (0-100) to a 0-1 scale.

    Not used by the engine, which compares t-scores with ``relative_cutoff_table``.
    Do not pass the result to :func:`classify_outcome`: its thresholds are
    floor-adjusted grades, a different scale. Available for external use.
    """
    for s in t_scores:
        if not math.isfinite(s):
            raise ValueError(f"normalize_t_scores received non-finite value: {s!r}")
    return [s / 100.0 for s in t_scores]


def check_dual_hurdle_pass(
    config: GradingConfig,
    midterm_aggregate: float | None,
    final_score: float | None,
) -> bool:
    """Check if an enrollment passes all hurdle requirements. True = passes.

    A component with a configured threshold but no value (``None``) fails,
    whatever the threshold is.
    """
    if not config.dual_hurdle or not config.component_pass_thresholds:
        return True
    if "midterm" in config.component_pass_thresholds:
        if midterm_aggregate is None or midterm_aggregate < config.component_pass_thresholds["midterm"]:
            return False
    if "final" in config.component_pass_thresholds:
        if final_score is None or final_score < config.component_pass_thresholds["final"]:
            return False
    return True

"""
Sobol sensitivity analysis for SynthEd simulation parameters.

Performs variance-based global sensitivity analysis using Sobol indices
(Saltelli et al., 2010) to identify which parameters most influence
dropout rate, engagement distribution, and GPA distribution.

Unlike OAT (one-at-a-time) sweeps, Sobol captures interaction effects
between parameters, revealing non-linear dependencies.

Requires: SALib (pip install SALib)
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from copy import copy
from dataclasses import dataclass, fields, replace
from numbers import Integral

import numpy as np
from SALib.analyze import sobol as sobol_analyze
from SALib.sample import sobol as sobol_sample

from ..agents.persona import PersonaConfig
from ..agents.population_moments import SELF_MEAN_RANGE, STRESS_MEAN_RANGE
from ..simulation.institutional import InstitutionalConfig
from ..utils.validation import is_finite_number
from ._seeds import checked_seeds
from ._sobol_cross import cross_indices
from ._sim_runner import MODULE_ALIASES, run_simulation_with_overrides
from .parameter_constraints import validate_parameter_domain, validate_theory_values

logger = logging.getLogger(__name__)

DEFAULT_SOBOL_SEEDS = (42, 7, 123)
INTERVAL_SCOPE = "95% intervals conditional on the sampled design and simulator seeds"
# An explicit seed (including zero) requests the legacy single realisation.
# None, like any other non-integer seed, is invalid.
_UNSET = object()

_WORKER_TIMEOUT_S = 300  # align with nsga2_calibrator
# Isolated re-run attempts for a sample that fails or stalls in the parallel
# pass. Total executions per sample = 1 (parallel pass) + up to this many
# isolated retries (each on a fresh executor, see _run_sample_isolated), so a
# single worker death costs at most one wasted retry.
_MAX_SAMPLE_RETRY_ATTEMPTS = 2
# Approximate number of progress messages per run.
_PROGRESS_REPORTS = 20

# Output metrics analysed by SobolAnalyzer.run(), in result order.
_ANALYSED_METRICS = ("dropout_rate", "mean_engagement", "mean_gpa")
# Per-parameter SobolResult fields, checked before a result is used.
_INDEX_FIELDS = ("s1", "s1_conf", "st", "st_conf")

# SALib adds the A and the B row of a base sample to its one AB row per parameter.
_BASE_ROWS_PER_SAMPLE = 2
# SALib's default, explicit so the variance check covers exactly its resamples.
_BOOTSTRAP_RESAMPLES = 100

# Why and where a metric was rejected (InvalidSobolMetricError messages).
_REASON_MISSING = "missing"
_REASON_WRONG_DIMENSION = "wrong_dimension"
_REASON_WRONG_LENGTH = "wrong_length"
_REASON_NON_FINITE = "non_finite"
_REASON_ZERO_VARIANCE = "zero_variance"
_REASON_INVALID_NAMES = "invalid_names"
_STAGE_INPUT = "input"    # simulation outputs, before SALib
_STAGE_OUTPUT = "output"  # sensitivity indices computed by SALib
# Error messages list at most this many row indices, plus the total count.
_MAX_REPORTED_INDICES = 10


# ─────────────────────────────────────────────
# Parameter space definition
# ─────────────────────────────────────────────

@dataclass(frozen=True)
class SobolParameter:
    """A single parameter in the Sobol analysis space."""
    name: str           # unique identifier, e.g. "config.employment_rate"
    lower: float        # lower bound
    upper: float        # upper bound
    description: str    # human-readable purpose
    log_scale: bool = False       # Phase 2: Optuna log-uniform sampling
    step: float | None = None     # Phase 2: discretization step

    def __post_init__(self):
        if self.lower >= self.upper:
            raise ValueError(
                f"SobolParameter '{self.name}': lower ({self.lower}) must be < upper ({self.upper})"
            )


# Prefix convention:
#   "config."   → PersonaConfig attribute
#   "engine."   → EngineConfig field (frozen, use replace())
#   "tinto."    → engine.tinto attribute
#   "bean."     → engine.bean_metzner attribute
#   "kember."   → engine.kember attribute
#   "baulke."   → engine.baulke attribute
#   "sdt."      → engine.sdt attribute
#   "rovai."    → engine.rovai attribute
#   "garrison." → engine.garrison attribute
#   "gonzalez." → engine.gonzalez attribute
#   "epstein."  → engine.epstein_axtell attribute
#   "moore."    → engine.moore attribute
#   "grading."  → GradingConfig field (frozen, use replace())
#   "inst."     → InstitutionalConfig field (frozen, use replace())

# Full parameter space: 66 parameters selected for theoretical importance
# and empirical impact on dropout/engagement/GPA outcomes.
SOBOL_PARAMETER_SPACE: tuple[SobolParameter, ...] = (
    # ── PersonaConfig: Population characteristics ──
    SobolParameter("config.employment_rate", 0.40, 0.95, "Employment prevalence"),
    SobolParameter("config.financial_stress_mean", *STRESS_MEAN_RANGE, "Mean financial stress"),
    SobolParameter("config.self_regulation_mean", *SELF_MEAN_RANGE, "Mean self-regulation"),
    SobolParameter("config.digital_literacy_mean", 0.30, 0.80, "Mean digital literacy"),
    SobolParameter("config.dropout_base_rate", 0.40, 0.95, "Dropout risk scaling base"),
    SobolParameter("config.has_family_rate", 0.20, 0.70, "Family responsibility rate"),
    SobolParameter("config.prior_gpa_mean", 1.5, 3.5, "Mean prior GPA"),
    SobolParameter("config.disability_rate", 0.02, 0.20, "Disability prevalence"),

    # ── Engine: Engagement update weights ──
    SobolParameter("engine._TINTO_ACADEMIC_WEIGHT", 0.02, 0.12, "Academic integration → engagement"),
    SobolParameter("engine._TINTO_SOCIAL_WEIGHT", 0.005, 0.05, "Social integration → engagement"),
    SobolParameter("engine._TINTO_DECAY_BASE", 0.02, 0.10, "Weekly engagement decay"),
    SobolParameter("engine._MOTIVATION_INTRINSIC_BOOST", 0.005, 0.04, "Intrinsic motivation boost"),
    SobolParameter("engine._MOTIVATION_AMOTIVATION_PENALTY", 0.01, 0.05, "Amotivation penalty"),
    SobolParameter("engine._TD_EFFECT_FACTOR", 0.01, 0.06, "Transactional distance effect"),
    SobolParameter("engine._CB_FEEDBACK_FACTOR", 0.005, 0.04, "Cost-benefit feedback"),
    SobolParameter("engine._MISSED_STREAK_PENALTY", 0.01, 0.08, "Missed assignment streak erosion"),

    # ── Bean & Metzner: Environmental pressure ──
    SobolParameter("bean._EMPLOYMENT_PRESSURE_FACTOR", 0.02, 0.08, "Employment pressure engagement erosion"),
    SobolParameter("bean._FAMILY_PRESSURE_FACTOR", 0.005, 0.04, "Family responsibility pressure"),
    SobolParameter("bean._FINANCIAL_PENALTY", 0.005, 0.03, "Financial stress penalty"),
    SobolParameter("bean._DISABILITY_PENALTY", 0.005, 0.03, "Disability engagement erosion"),
    SobolParameter("bean._SHOCK_BASE_PROB", 0.02, 0.08, "Weekly shock probability"),
    SobolParameter("bean._SHOCK_EMPLOY_WEIGHT", 0.1, 0.5, "Employment → shock risk"),
    SobolParameter("bean._SHOCK_STRESS_WEIGHT", 0.2, 0.6, "Financial stress → shock risk"),

    # ── Kember: Cost-benefit ──
    SobolParameter("kember._QUALITY_FACTOR", 0.01, 0.08, "Quality → cost-benefit sensitivity"),
    SobolParameter("kember._MISSED_PENALTY", 0.01, 0.06, "Missed assignment → cost-benefit"),
    SobolParameter("kember._GPA_CB_FACTOR", 0.003, 0.02, "Perceived mastery → cost-benefit sensitivity"),
    SobolParameter("kember._OC_FACTOR", 0.005, 0.03, "Opportunity cost pressure per week"),

    # ── Baulke: Dropout phase thresholds ──
    SobolParameter("baulke._NONFIT_ENG_THRESHOLD", 0.30, 0.55, "Non-fit perception trigger"),
    SobolParameter("baulke._NONFIT_MASTERY_THRESHOLD", 0.25, 0.55, "Mastery below this → non-fit"),
    SobolParameter("baulke._TRIGGER_MASTERY_THRESHOLD", 0.15, 0.45, "Mastery below this → phase 4-5 trigger"),
    SobolParameter("baulke._DECISION_RISK_MULTIPLIER", 0.10, 0.50, "Phase 5 risk multiplier"),
    SobolParameter("baulke._PHASE_2_TO_3_ENG", 0.20, 0.45, "Phase 2→3 threshold"),
    SobolParameter("baulke._PHASE_3_TO_4_ENG", 0.15, 0.35, "Phase 3→4 threshold"),

    # ── SDT: Motivation dynamics ──
    SobolParameter("sdt._COMPETENCE_QUALITY_FACTOR", 0.02, 0.10, "Quality → competence need"),
    SobolParameter("sdt._COMPETENCE_EROSION", 0.005, 0.04, "Competence erosion rate"),
    SobolParameter("sdt._COMPETENCE_GPA_FACTOR", 0.003, 0.015, "Perceived mastery → competence anchoring"),
    SobolParameter("sdt._INTRINSIC_THRESHOLD", 0.45, 0.75, "Threshold for intrinsic shift"),

    # ── Rovai: Persistence ──
    SobolParameter("rovai._REGULATION_FACTOR", 0.01, 0.06, "Self-regulation → engagement buffer"),
    SobolParameter("rovai._FLOOR_SCALE", 0.30, 0.70, "Engagement floor scale"),
    SobolParameter("rovai._DISABILITY_FLOOR_PENALTY", 0.20, 0.60, "Disability floor penalty"),

    # ── Tinto: Integration ──
    SobolParameter("tinto._ACADEMIC_QUALITY_FACTOR", 0.02, 0.10, "Quality → academic integration"),
    SobolParameter("tinto._ACADEMIC_EROSION", 0.005, 0.04, "Academic integration erosion"),
    SobolParameter("tinto._ISOLATION_EROSION", 0.01, 0.06, "Social isolation erosion"),

    # ── Gonzalez: Academic exhaustion ──
    SobolParameter("gonzalez._ASSIGNMENT_LOAD_WEIGHT", 0.01, 0.05, "Assignment load → exhaustion"),
    SobolParameter("gonzalez._RECOVERY_BASE", 0.01, 0.06, "Exhaustion recovery rate"),
    SobolParameter("gonzalez._ENGAGEMENT_IMPACT", 0.01, 0.08, "Exhaustion → engagement drag"),

    # ── Garrison: Community of Inquiry ──
    SobolParameter("garrison._SOCIAL_DECAY", 0.005, 0.04, "Social presence weekly decay"),
    SobolParameter("garrison._COGNITIVE_QUALITY_FACTOR", 0.01, 0.08, "Quality → cognitive presence"),

    # ── Moore: Transactional distance ──
    SobolParameter("moore._STRUCTURE_WEIGHT", 0.15, 0.50, "Course structure → TD"),
    SobolParameter("moore._DIALOGUE_WEIGHT", 0.15, 0.45, "Dialogue → TD reduction"),

    # ── Engine: Assignment/Exam quality weights (GPA drivers) ──
    SobolParameter("engine._ASSIGN_GPA_WEIGHT", 0.10, 0.40, "Prior GPA → assignment quality"),
    SobolParameter("engine._ASSIGN_ENG_WEIGHT", 0.10, 0.40, "Engagement → assignment quality"),
    SobolParameter("engine._ASSIGN_EFFICACY_WEIGHT", 0.05, 0.35, "Self-efficacy → assignment quality"),
    SobolParameter("engine._EXAM_GPA_WEIGHT", 0.05, 0.35, "Prior GPA → exam quality"),
    SobolParameter("engine._EXAM_ENG_WEIGHT", 0.05, 0.35, "Engagement → exam quality"),
    SobolParameter("engine._EXAM_EFFICACY_WEIGHT", 0.05, 0.35, "Self-efficacy → exam quality"),
    SobolParameter("engine._ASSIGN_SUBMIT_BASE", 0.15, 0.50, "Base assignment submission probability"),

    # ── GradingConfig (Phase 5) ──
    # The pass threshold starts just above the highest grade floor, because
    # GradingConfig rejects a pass threshold that every graded enrollment reaches.
    SobolParameter("grading.grade_floor", 0.30, 0.55, "Structural grade floor (partial credit)"),
    SobolParameter("grading.pass_threshold", 0.551, 0.72, "Pass/fail classification threshold (transcript scale)"),
    SobolParameter("grading.distinction_threshold", 0.65, 0.85, "Distinction classification threshold (transcript scale)"),
    SobolParameter("grading.late_penalty", 0.00, 0.15, "Quality penalty for late assignment submission"),

    # ── InstitutionalConfig (Phase 3.5) ──
    SobolParameter("inst.instructional_design_quality", 0.0, 1.0,
                   "Course design clarity and scaffolding quality"),
    SobolParameter("inst.teaching_presence_baseline", 0.2, 0.8,
                   "Baseline teaching presence from institutional design"),
    SobolParameter("inst.support_services_quality", 0.0, 1.0,
                   "Counseling, tutoring, advising effectiveness"),
    SobolParameter("inst.technology_quality", 0.0, 1.0,
                   "LMS usability and platform reliability"),
    SobolParameter("inst.curriculum_flexibility", 0.0, 1.0,
                   "Course adaptability for diverse learners"),
)


def resolve_parameters(
    parameters: Iterable[SobolParameter] | None,
    *,
    strict_phase_order: bool = False,
) -> tuple[SobolParameter, ...]:
    """Return the parameters an analysis will vary, checked before any work.

    Only ``None`` selects ``SOBOL_PARAMETER_SPACE``. An empty selection usually
    comes from a filter that removed everything, so it is an error rather than
    a silent request for the far more expensive default space. Ranges that the
    engine could reject for some samples are an error too.
    """
    selected = SOBOL_PARAMETER_SPACE if parameters is None else tuple(parameters)
    if not selected:
        raise ValueError("parameters must not be empty; use None for defaults")
    validate_parameter_domain(selected, strict_phase_order=strict_phase_order)
    return selected


def optimizer_screen_parameters(
    parameters: Iterable[SobolParameter] | None = None,
    *,
    strict_phase_order: bool = False,
) -> tuple[SobolParameter, ...]:
    """Use the optimizer's search space or an explicit subset with identical bounds."""
    eligible = tuple(p for p in SOBOL_PARAMETER_SPACE if not p.name.startswith(("config.", "inst.")))
    if parameters is None:
        return resolve_parameters(eligible, strict_phase_order=strict_phase_order)
    selected = resolve_parameters(parameters, strict_phase_order=strict_phase_order)
    bounds = {p.name: (p.lower, p.upper) for p in eligible}
    for p in selected:
        if bounds.get(p.name) != (p.lower, p.upper):
            raise ValueError(f"{p.name}: optimizer screening requires an eligible built-in parameter and bounds")
    return selected


# ─────────────────────────────────────────────
# Results
# ─────────────────────────────────────────────

@dataclass(frozen=True)
class SobolResult:
    """Indices for one output. Intervals condition on this design and these seeds.

    st_by_seed has one parameter vector per seed. st_seed_mean uses the
    row-averaged response. st_mean_of_indices averages the individual STs.
    The *_conf half-widths do not locate asymmetric percentile endpoints.
    """
    metric: str                         # "dropout_rate", "mean_engagement", "mean_gpa"
    parameter_names: tuple[str, ...]    # parameter names in order
    s1: tuple[float, ...]              # first-order indices
    s1_conf: tuple[float, ...]         # first-order confidence intervals
    st: tuple[float, ...]              # total-order indices
    st_conf: tuple[float, ...]         # total-order confidence intervals
    n_simulations: int                  # total simulations run
    seed: int | None = None             # simulator and bootstrap, unknown in legacy results
    sample_seed: int | None = None      # design, unknown for an externally supplied matrix
    seeds: tuple[int, ...] = ()
    estimator: str = "single_seed"
    contains_seed_noise: bool = True
    interval_scope: str = INTERVAL_SCOPE
    st_low: tuple[float, ...] = ()
    st_high: tuple[float, ...] = ()
    st_by_seed: tuple[tuple[float, ...], ...] = ()
    st_seed_mean: tuple[float, ...] = ()
    st_mean_of_indices: tuple[float, ...] = ()
    optimizer_profile: str | None = None


@dataclass(frozen=True)
class SobolRanking:
    """Ranked parameter importance for a single metric."""
    parameter: str
    s1: float           # first-order (direct effect)
    st: float           # total-order (direct + interaction effects)
    interaction: float  # st - s1 (pure interaction contribution)
    rank: int           # 1 = most important
    st_low: float | None = None
    st_high: float | None = None
    interval_includes_zero: bool | None = None
    st_by_seed: tuple[float, ...] = ()
    st_seed_mean: float | None = None
    st_mean_of_indices: float | None = None
    contains_seed_noise: bool = True
    selected: bool | None = None


# ─────────────────────────────────────────────
# Metric validity
# ─────────────────────────────────────────────

class InvalidSobolMetricError(ValueError):
    """Raised when a metric cannot support a sensitivity statement.

    Sobol indices divide by the output variance, so a non-finite or constant
    output has no defined sensitivity. SALib returns NaN or zero indices in
    those cases, and ranking turned both into zero importance. Re-running the
    same seeded simulation gives the same value, so this error is never retried.
    """


def _invalid_metric(metric: str, reason: str, stage: str, detail: str) -> InvalidSobolMetricError:
    """Build the error with the metric, reason and stage in a fixed order."""
    return InvalidSobolMetricError(
        f"Sobol metric {metric} is invalid: {reason} at the {stage} stage; {detail}"
    )


def _describe_indices(indices: Sequence[int] | np.ndarray) -> str:
    """List the first bad indices and the total, so long lists stay readable."""
    shown = [int(i) for i in indices[:_MAX_REPORTED_INDICES]]
    return f"bad indices {shown} ({len(indices)} in total)"


def _validate_finite_vector(metric: str, values: np.ndarray, n_expected: int, stage: str) -> None:
    """Require a one-dimensional, complete and finite vector."""
    if values.ndim != 1:
        raise _invalid_metric(
            metric, _REASON_WRONG_DIMENSION, stage, f"expected 1 dimension, got {values.ndim}",
        )
    if len(values) != n_expected:
        raise _invalid_metric(
            metric, _REASON_WRONG_LENGTH, stage, f"expected {n_expected} values, got {len(values)}",
        )
    bad = np.flatnonzero(~np.isfinite(values))
    if bad.size:
        raise _invalid_metric(metric, _REASON_NON_FINITE, stage, _describe_indices(bad))


def _select_base_rows(values: np.ndarray, n_parameters: int) -> np.ndarray:
    """Return the outputs of the A and B rows, or none for an incomplete design.

    SALib normalises every index by the variance of these rows alone, so they
    decide whether sensitivity is defined. Each base sample gives one A row,
    one AB row per parameter and one B row, in that order. Other lengths have
    no such layout, and SALib rejects them itself.
    """
    rows_per_sample = n_parameters + _BASE_ROWS_PER_SAMPLE
    if len(values) % rows_per_sample != 0:
        return values[:0]
    return np.concatenate((values[::rows_per_sample], values[rows_per_sample - 1::rows_per_sample]))


def _validate_metric_values(
    metric: str, values: np.ndarray, n_expected: int, *, n_parameters: int,
) -> None:
    """Require simulation outputs for which Sobol indices are defined.

    The constancy tests are exact: any tolerance would be an invented threshold
    between "no effect" and "small effect".
    """
    _validate_finite_vector(metric, values, n_expected, _STAGE_INPUT)
    if np.ptp(values) == 0:
        raise _invalid_metric(
            metric, _REASON_ZERO_VARIANCE, _STAGE_INPUT,
            f"all {n_expected} values equal {values[0]}, so sensitivity is undefined",
        )
    base_values = _select_base_rows(values, n_parameters)
    if base_values.size and np.ptp(base_values) == 0:
        raise _invalid_metric(
            metric, _REASON_ZERO_VARIANCE, _STAGE_INPUT,
            f"all {base_values.size} base rows (A and B) equal {base_values[0]}, "
            f"so sensitivity is undefined although other rows vary",
        )


def _validate_bootstrap(
    metric: str, values: np.ndarray, n_parameters: int, seed: np.random.SeedSequence,
) -> None:
    """Reject a constant A/B resample even if SALib returns finite intervals."""
    blocks = values.reshape(-1, n_parameters + _BASE_ROWS_PER_SAMPLE)
    a, b = blocks[:, 0], blocks[:, -1]
    # SALib draws one column of paired base indices per bootstrap replicate.
    # Compare extrema directly. Variance can round above zero for identical inputs.
    indices = np.random.default_rng(seed).integers(len(a), size=(len(a), _BOOTSTRAP_RESAMPLES))
    minimum = np.minimum(a, b)[indices].min(axis=0)
    maximum = np.maximum(a, b)[indices].max(axis=0)
    constant = np.flatnonzero(minimum == maximum)
    if constant.size:
        raise _invalid_metric(
            metric, _REASON_ZERO_VARIANCE, _STAGE_INPUT,
            f"constant bootstrap base rows (A and B), {_describe_indices(constant)}. "
            "Increase the number of base samples or students.",
        )


def _collect_metric(
    metric: str, outputs: list[dict], n_expected: int, *, n_parameters: int,
) -> np.ndarray:
    """Extract one metric in row order and validate it before analysis."""
    missing = [i for i, output in enumerate(outputs) if metric not in output]
    if missing:
        raise _invalid_metric(metric, _REASON_MISSING, _STAGE_INPUT, _describe_indices(missing))
    values = np.array([output[metric] for output in outputs], dtype=float)
    _validate_metric_values(metric, values, n_expected, n_parameters=n_parameters)
    return values


def _validate_indices(result: SobolResult) -> None:
    """Require one finite value per parameter in every index and interval."""
    fields_to_check = list(_INDEX_FIELDS)
    if result.seeds or result.st_low or result.st_high:
        fields_to_check.extend(("st_low", "st_high"))
    for key in ("st_seed_mean", "st_mean_of_indices"):
        if result.seeds or getattr(result, key):
            fields_to_check.append(key)
    if len(result.st_by_seed) != len(result.seeds):
        raise _invalid_metric(result.metric, _REASON_WRONG_LENGTH, _STAGE_OUTPUT, "expected one ST vector per seed")
    for seed, values in zip(result.seeds, result.st_by_seed, strict=True):
        _validate_finite_vector(
            f"{result.metric} ST seed {seed}", np.asarray(values), len(result.parameter_names), _STAGE_OUTPUT,
        )
    for field_name in fields_to_check:
        _validate_finite_vector(
            f"{result.metric} {field_name}",
            np.asarray(getattr(result, field_name), dtype=float),
            len(result.parameter_names),
            _STAGE_OUTPUT,
        )
    if any(lo > hi for lo, hi in zip(result.st_low, result.st_high, strict=True)):
        raise _invalid_metric(result.metric, "invalid_interval", _STAGE_OUTPUT, "ST lower bound exceeds upper")


def _validate_names(result: SobolResult) -> None:
    """Require distinct, non-empty names, because rankings select by name."""
    seen: set[str] = set()
    bad = []
    for i, name in enumerate(result.parameter_names):
        if not name or name in seen:
            bad.append(i)
        seen.add(name)
    if bad:
        raise _invalid_metric(
            result.metric, _REASON_INVALID_NAMES, _STAGE_OUTPUT, _describe_indices(bad),
        )


def _log_progress(completed: int, n_total: int) -> None:
    """Log simulation progress about ``_PROGRESS_REPORTS`` times per run."""
    if completed % max(1, n_total // _PROGRESS_REPORTS) == 0:
        logger.info("  Progress: %d/%d (%.0f%%)", completed, n_total, completed / n_total * 100)


# ─────────────────────────────────────────────
# Analyzer
# ─────────────────────────────────────────────

def _integer_seed(value: object, name: str) -> int:
    """Reject mutable random generators and keep result metadata JSON-safe."""
    if isinstance(value, (bool, np.timedelta64)) or not isinstance(value, Integral) or value < 0:
        raise ValueError(f"{name} must be a nonnegative integer")
    return int(value)


class SobolAnalyzer:
    """
    Variance-based global sensitivity analysis for SynthEd.

    Uses Saltelli sampling (SALib) to efficiently explore the parameter
    space and compute Sobol first-order (S1) and total-order (ST) indices.

    S1: fraction of output variance explained by parameter alone.
    ST: fraction of output variance explained by parameter + all interactions.
    ST - S1: pure interaction contribution.

    Usage:
        analyzer = SobolAnalyzer(n_students=200, seeds=(42, 7, 123))
        results = analyzer.run(n_samples=128)
        rankings = analyzer.rank(results[0])
    """

    def __init__(
        self,
        parameters: tuple[SobolParameter, ...] | None = None,
        n_students: int = 200,
        seed: int | object = _UNSET,
        n_workers: int = 1,
        sample_seed: int | None = None,
        *,
        seeds: Iterable[int] | None = None,
        strict_phase_order: bool = False,
        optimizer_profile: str | None = None,
    ):
        """Default to paired simulations. Use seed or a one-item list for a single noisy ST.

        With an optimizer profile, vary only searchable parameters and reuse
        NSGA-II's persona and institutional settings. The optimizer uses
        runner defaults for unsampled grading fields and the environment.

        Set strict_phase_order to reject overlapping raw Baulke engagement gates.
        """
        self.n_students = n_students
        if seed is not _UNSET:
            if seeds is not None:
                raise ValueError("Provide either seed or seeds")
            self._seeds: tuple[int, ...] = (_integer_seed(seed, "seed"),)
        else:
            self._seeds = DEFAULT_SOBOL_SEEDS if seeds is None else checked_seeds(seeds, "seeds")
        self._sample_seed = None if sample_seed is None else _integer_seed(sample_seed, "sample_seed")
        self.optimizer_profile = optimizer_profile
        self._fixed_overrides: dict[str, float] = {}
        if optimizer_profile is None:
            self.parameters = resolve_parameters(parameters, strict_phase_order=strict_phase_order)
            self._default_config = PersonaConfig()
        else:
            # Imported here because the calibrator itself uses SobolAnalyzer.
            from ..benchmarks.profiles import PROFILES
            from .nsga2_calibrator import NSGAIICalibrator

            if optimizer_profile not in PROFILES:
                raise ValueError(f"Unknown optimizer profile {optimizer_profile!r}")
            profile = PROFILES[optimizer_profile]
            self.parameters = optimizer_screen_parameters(parameters, strict_phase_order=strict_phase_order)
            self._default_config = profile.persona_config
            self._fixed_overrides = NSGAIICalibrator()._build_fixed_overrides(profile)
        self._strict_phase_order = strict_phase_order
        self._n_workers = max(1, n_workers)
        self._problem = self._build_problem()
        self._validate_parameters()

    @property
    def seeds(self) -> tuple[int, ...]:
        """Ordered simulator replicates, all using one shared sample design."""
        return self._seeds

    @property
    def seed(self) -> int:
        """First simulator seed, also the bootstrap and default design seed."""
        return self.seeds[0]

    @seed.setter
    def seed(self, value: int) -> None:
        self._seeds = (_integer_seed(value, "seed"),)

    @property
    def sample_seed(self) -> int:
        """Effective design seed. An explicit override leaves simulation and bootstrap alone."""
        return self.seed if self._sample_seed is None else self._sample_seed

    def _validate_parameters(self) -> None:
        """Verify all parameter names resolve to real attributes.

        Catches typos and stale names at setup time rather than after
        thousands of simulations produce meaningless indices.
        """
        from ..simulation.engine import SimulationEngine
        from ..simulation.environment import ODLEnvironment

        config_fields = {f.name for f in fields(PersonaConfig)}
        engine = SimulationEngine(environment=ODLEnvironment(), seed=0)

        for p in self.parameters:
            prefix, _, attr = p.name.partition(".")
            if prefix == "config":
                if attr not in config_fields:
                    raise ValueError(f"Unknown PersonaConfig field: '{attr}' in {p.name}")
            elif prefix == "engine":
                if not hasattr(engine.cfg, attr):
                    raise ValueError(f"Unknown EngineConfig field: '{attr}' in {p.name}")
            elif prefix == "inst":
                inst_fields = {f.name for f in fields(InstitutionalConfig)}
                if attr not in inst_fields:
                    raise ValueError(f"Unknown InstitutionalConfig field: '{attr}'")
            elif prefix == "grading":
                from ..simulation.grading import GradingConfig as _GC
                grading_fields = {f.name for f in fields(_GC)}
                if attr not in grading_fields:
                    raise ValueError(f"Unknown GradingConfig field: '{attr}' in {p.name}")
            elif prefix in MODULE_ALIASES:
                module = getattr(engine, MODULE_ALIASES[prefix])
                if not hasattr(module, attr):
                    raise ValueError(
                        f"Unknown attribute '{attr}' on {prefix} module in {p.name}"
                    )
            else:
                raise ValueError(f"Unknown parameter prefix: '{prefix}' in {p.name}")

    def _build_problem(self) -> dict:
        """Build SALib problem definition from parameter space."""
        return {
            "num_vars": len(self.parameters),
            "names": [p.name for p in self.parameters],
            "bounds": [[p.lower, p.upper] for p in self.parameters],
        }

    def generate_samples(self, n_samples: int = 128) -> np.ndarray:
        """
        Generate Sobol (Saltelli) sample matrix.

        With calc_second_order=False, total = n_samples * (D + 2).
        Default: 128 * (66 + 2) = 8,704 rows per simulation seed.
        """
        if not isinstance(n_samples, Integral) or isinstance(n_samples, bool) or n_samples < 1:
            raise ValueError(f"n_samples must be a positive integer, got {n_samples!r}")
        # The simulator and bootstrap use the root stream. StudentFactory
        # reserves children 0 and 1 for names and backstories. Recreate the
        # design stream on every call so earlier samples cannot advance it.
        design = np.random.SeedSequence(self.sample_seed, spawn_key=(2,))
        return sobol_sample.sample(
            self._problem, n_samples, calc_second_order=False, seed=np.random.default_rng(design),
        )

    def run(
        self,
        n_samples: int = 128,
        sample_matrix: np.ndarray | None = None,
    ) -> list[SobolResult]:
        """
        Run full Sobol analysis: sample → simulate → analyze.

        Args:
            n_samples: Base sample count for Sobol (n*(D+2) rows per seed).
            sample_matrix: Pre-generated sample matrix (overrides n_samples), with one
                column per parameter and a multiple of D + 2 rows.

        Returns:
            List of SobolResult for each output metric:
            [dropout_rate, mean_engagement, mean_gpa].

        Raises:
            ValueError: Before the first simulation, if ``n_samples`` is not a positive
                integer or the sample matrix has another shape, a cell that is not a
                finite number, or theory limits that are out of order.
            InvalidSobolMetricError: If any metric is missing, non-finite or
                constant over all rows, base rows or a bootstrap resample, or
                any computed index is non-finite.
                Every metric is checked before the first one is analysed.
        """
        if sample_matrix is None:
            sample_seed = self.sample_seed
            samples = self.generate_samples(n_samples)
        else:
            sample_seed = None  # A supplied matrix does not establish how it was generated.
            samples = np.asarray(sample_matrix)
            self._validate_sample_matrix(samples)
        n_total = len(samples)
        logger.info(
            "Sobol analysis: %d parameters, %d simulations, seeds %s. %s.",
            len(self.parameters), n_total * len(self.seeds), self.seeds, INTERVAL_SCOPE,
        )
        if len(self.seeds) == 1:
            logger.warning("Single-seed Sobol ST contains seed noise.")

        # A separate runner keeps each seed fixed through parallel retries.
        # The design and the caller's seed configuration never change.
        vectors: dict[str, list[np.ndarray]] = {metric: [] for metric in _ANALYSED_METRICS}
        for sim_seed in self.seeds:
            runner = copy(self)
            runner.seed = sim_seed
            outputs = runner._run_simulations(samples)
            for metric in _ANALYSED_METRICS:
                values = _collect_metric(metric, outputs, n_total, n_parameters=len(self.parameters))
                vectors[metric].append(values)

        # SALib treats integer zero as unseeded. Replay its paired draws
        # independently for each metric, including the row-mean diagnostic.
        seed = np.random.SeedSequence(self.seed)
        means = {}
        for metric, rows in vectors.items():
            for values in rows:
                _validate_bootstrap(metric, values, len(self.parameters), seed)
            if len(rows) > 1:
                means[metric] = np.mean(rows, axis=0)
                _validate_metric_values(metric, means[metric], n_total, n_parameters=len(self.parameters))
                _validate_bootstrap(metric, means[metric], len(self.parameters), seed)
        return [
            self._screen_metric(metric, rows, means.get(metric), seed, sample_seed)
            for metric, rows in vectors.items()
        ]

    def _screen_metric(
        self, metric: str, rows: list[np.ndarray], mean: np.ndarray | None,
        seed: np.random.SeedSequence, sample_seed: int | None,
    ) -> SobolResult:
        """Use the same simulations for selection and both descriptive comparisons."""
        n = len(rows[0])
        per_seed = [self._analyze_metric(metric, x, n, seed, sample_seed=sample_seed) for x in rows]
        if mean is None:
            single = per_seed[0]
            result = replace(
                single, seeds=self.seeds, st_by_seed=(single.st,),
                st_seed_mean=single.st, st_mean_of_indices=single.st,
                st_low=tuple(x - w for x, w in zip(single.st, single.st_conf, strict=True)),
                st_high=tuple(x + w for x, w in zip(single.st, single.st_conf, strict=True)),
            )
            _validate_indices(result)
            return result

        blocks = np.asarray(rows).reshape(len(rows), -1, len(self.parameters) + _BASE_ROWS_PER_SAMPLE)
        try:
            cross = cross_indices(blocks, seed=self.seed)
        except ValueError as exc:
            raise _invalid_metric(metric, "cross_seed", _STAGE_OUTPUT, str(exc)) from exc
        st_by_seed = tuple(row.st for row in per_seed)
        result = SobolResult(
            metric=metric, parameter_names=per_seed[0].parameter_names,
            s1=tuple(cross.s1.tolist()), s1_conf=tuple(cross.s1_conf.tolist()),
            st=tuple(cross.st.tolist()), st_conf=tuple(cross.st_conf.tolist()),
            n_simulations=n * len(rows), seed=self.seed, sample_seed=sample_seed,
            optimizer_profile=self.optimizer_profile,
            seeds=self.seeds, estimator="cross_seed", contains_seed_noise=False,
            st_low=tuple(cross.st_low.tolist()), st_high=tuple(cross.st_high.tolist()),
            st_by_seed=st_by_seed,
            st_seed_mean=self._analyze_metric(metric, mean, n, seed, sample_seed=sample_seed).st,
            st_mean_of_indices=tuple(np.mean(st_by_seed, axis=0).tolist()),
        )
        _validate_indices(result)
        return result

    def _validate_sample_matrix(self, samples: np.ndarray) -> None:
        """Raise ``ValueError`` unless every row is a complete sample of the design."""
        n_parameters = self._problem["num_vars"]
        rows_per_sample = n_parameters + _BASE_ROWS_PER_SAMPLE
        if (
            samples.ndim != 2 or samples.shape[1] != n_parameters
            or len(samples) == 0 or len(samples) % rows_per_sample != 0
        ):
            raise ValueError(
                f"sample_matrix must have shape (n * {rows_per_sample}, {n_parameters}) "
                f"with n >= 1, got {samples.shape}"
            )
        for i, row in enumerate(samples):
            overrides = dict(zip(self._problem["names"], row))
            try:
                for parameter, value in zip(self.parameters, row, strict=True):
                    if not is_finite_number(value):
                        raise ValueError(f"{parameter.name} must be a finite number, got {value!r}")
                    if self.optimizer_profile is not None and not parameter.lower <= value <= parameter.upper:
                        raise ValueError(
                            f"{parameter.name}={value} is outside optimizer bounds "
                            f"[{parameter.lower}, {parameter.upper}]"
                        )
                validate_theory_values(overrides, strict_phase_order=self._strict_phase_order)
                targets = {
                    key: overrides[f"config.{key}"]
                    for key in ("self_regulation_mean", "self_regulation_std", "financial_stress_mean")
                    if f"config.{key}" in overrides
                }
                if targets:
                    replace(self._default_config, **targets)
            except ValueError as exc:
                raise ValueError(f"sample_matrix row {i}: {exc}") from exc

    def _analyze_metric(
        self, metric: str, values: np.ndarray, n_total: int, seed: np.random.SeedSequence,
        *, sample_seed: int | None,
    ) -> SobolResult:
        """Compute the Sobol indices of one validated metric."""
        si = sobol_analyze.analyze(
            self._problem, values, calc_second_order=False,
            num_resamples=_BOOTSTRAP_RESAMPLES, seed=seed,
        )
        result = SobolResult(
            metric=metric,
            parameter_names=tuple(self._problem["names"]),
            s1=tuple(float(v) for v in si["S1"]),
            s1_conf=tuple(float(v) for v in si["S1_conf"]),
            st=tuple(float(v) for v in si["ST"]),
            st_conf=tuple(float(v) for v in si["ST_conf"]),
            n_simulations=n_total,
            seed=self.seed,
            sample_seed=sample_seed,
            optimizer_profile=self.optimizer_profile,
        )
        _validate_indices(result)
        return result

    def rank(self, result: SobolResult, top_n: int | None = None) -> list[SobolRanking]:
        """
        Rank parameters by total-order index (ST) for a given metric.

        Args:
            result: SobolResult from run().
            top_n: Return only top N parameters (None = all).

        Returns:
            Sorted list of SobolRanking, most important first.

        Raises:
            InvalidSobolMetricError: If names are empty or repeated, or an
                index or interval is non-finite or has the wrong length.
        """
        _validate_names(result)
        _validate_indices(result)
        order = sorted(range(len(result.st)), key=result.st.__getitem__, reverse=True)
        ranked = []
        for rank, i in enumerate(order[:top_n], start=1):
            # Old serialized results have only the symmetric confidence half-width.
            low = result.st_low[i] if result.st_low else result.st[i] - result.st_conf[i]
            high = result.st_high[i] if result.st_high else result.st[i] + result.st_conf[i]
            ranked.append(SobolRanking(
                parameter=result.parameter_names[i], s1=result.s1[i], st=result.st[i],
                interaction=result.st[i] - result.s1[i], rank=rank,
                st_low=low, st_high=high, interval_includes_zero=low <= 0 <= high,
                st_by_seed=tuple(row[i] for row in result.st_by_seed),
                st_seed_mean=result.st_seed_mean[i] if result.st_seed_mean else None,
                st_mean_of_indices=result.st_mean_of_indices[i] if result.st_mean_of_indices else None,
                contains_seed_noise=result.contains_seed_noise,
            ))
        return ranked

    # ─────────────────────────────────────────
    # Internal: simulation runner
    # ─────────────────────────────────────────

    @staticmethod
    def _result_with_retry(attempt_fn, *, max_attempts, label):
        """Call ``attempt_fn`` up to ``max_attempts`` times; return first success.

        Sobol's Saltelli matrix has a rigid row count and order, so a failed
        sample cannot be dropped without corrupting the indices. Rather than
        zero-fill (which silently contaminates the sensitivity estimates),
        retry the sample and, if every attempt fails, raise so the run aborts.
        """
        last_exc: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                return attempt_fn()
            except Exception as exc:  # noqa: BLE001 - any worker failure is retryable
                last_exc = exc
                logger.warning(
                    "%s attempt %d/%d failed: %s", label, attempt, max_attempts, exc,
                )
        raise RuntimeError(
            f"{label} failed after {max_attempts} attempts; aborting Sobol "
            f"analysis to avoid contaminating sensitivity indices with "
            f"placeholder values"
        ) from last_exc

    @staticmethod
    def _run_sample_isolated(worker, overrides):
        """Run a single sample in a throwaway one-worker pool, with timeout.

        Retries use a *fresh* executor so a pool broken by an earlier worker
        death (``BrokenProcessPool``) cannot doom the retry; the per-worker
        timeout still bounds a hung sample.
        """
        from concurrent.futures import ProcessPoolExecutor

        retry_pool = ProcessPoolExecutor(max_workers=1)
        try:
            return retry_pool.submit(worker, overrides=overrides).result(
                timeout=_WORKER_TIMEOUT_S
            )
        finally:
            retry_pool.shutdown(wait=False, cancel_futures=True)

    def _run_simulations(self, samples: np.ndarray) -> list[dict]:
        """Run one simulation per sample row, collecting output metrics."""
        override_list = [
            {**self._fixed_overrides, **dict(zip(self._problem["names"], row, strict=True))}
            for row in samples
        ]
        if self._n_workers <= 1:
            return self._run_sequential(override_list)
        return self._run_parallel(override_list)

    def _run_sequential(self, override_list: list[dict]) -> list[dict]:
        """Run every row in this process (deterministic, default)."""
        n_total = len(override_list)
        outputs = []
        for overrides in override_list:
            outputs.append(run_simulation_with_overrides(
                overrides, self.n_students, self.seed, self._default_config,
                calibration_mode=True,
            ))
            _log_progress(len(outputs), n_total)
        return outputs

    def _run_parallel(self, override_list: list[dict]) -> list[dict]:
        """Run every row once in a shared pool, then retry the missing ones.

        Follows the ``nsga2_calibrator._run_parallel`` pattern.
        """
        from concurrent.futures import ProcessPoolExecutor
        from functools import partial

        worker = partial(
            run_simulation_with_overrides,
            n_students=self.n_students,
            seed=self.seed,
            default_config=self._default_config,
            calibration_mode=True,
        )
        n_total = len(override_list)
        logger.info("Running %d simulations with %d workers...", n_total, self._n_workers)

        pool = ProcessPoolExecutor(max_workers=self._n_workers)
        try:
            future_to_idx = self._submit_samples(pool, worker, override_list)
            outputs = self._collect_outputs(future_to_idx, n_total)
        finally:
            # wait=False keeps normal completion fast (as_completed has already
            # drained every future there, so nothing leaks). On the rare
            # FuturesTimeout path, still-running workers finish in the background
            # rather than being joined — a transient _n_workers+1 over-subscription
            # during isolated retries, preferable to re-introducing the very stall
            # that caused the timeout.
            pool.shutdown(wait=False, cancel_futures=True)
        return self._retry_missing(worker, override_list, outputs)

    @staticmethod
    def _submit_samples(pool, worker, override_list: list[dict]) -> dict:
        """Submit rows in order and map each accepted future to its row index.

        A worker death can break the pool while rows are still being submitted.
        The futures accepted so far are kept, because some may hold results;
        the caller retries every row that ends up without one.
        """
        from concurrent.futures.process import BrokenProcessPool

        n_total = len(override_list)
        future_to_idx = {}
        for i, overrides in enumerate(override_list):
            try:
                future = pool.submit(worker, overrides=overrides)
            except BrokenProcessPool as exc:
                logger.warning(
                    "Worker pool broke while submitting the sample at index %d; "
                    "%d of %d sample(s) not submitted and will be retried in isolation: %s",
                    i, n_total - i, n_total, exc,
                )
                break
            future_to_idx[future] = i
        return future_to_idx

    @staticmethod
    def _collect_outputs(future_to_idx: dict, n_total: int) -> list[dict | None]:
        """Collect accepted futures by row index; rows without a result stay ``None``."""
        from concurrent.futures import TimeoutError as FuturesTimeout, as_completed

        outputs: list[dict | None] = [None] * n_total
        if not future_to_idx:
            return outputs
        completed = 0
        try:
            for future in as_completed(future_to_idx, timeout=min(_WORKER_TIMEOUT_S * n_total, 86400)):
                idx = future_to_idx[future]
                try:
                    outputs[idx] = future.result()
                except Exception as exc:  # noqa: BLE001 - any worker failure is retryable
                    logger.warning(
                        "Sobol simulation %d/%d failed in the parallel pass: %s",
                        idx + 1, n_total, exc,
                    )
                completed += 1
                _log_progress(completed, n_total)
        except FuturesTimeout:
            logger.warning(
                "Parallel pass exceeded its time budget; %d sample(s) unfinished "
                "and will be retried in isolation.",
                sum(1 for o in outputs if o is None),
            )
        return outputs

    def _retry_missing(
        self, worker, override_list: list[dict], outputs: list[dict | None],
    ) -> list[dict]:
        """Fill every row without a result, or raise if one cannot be recovered.

        Any such row — failed, unfinished or never submitted — is retried in
        isolation on a fresh executor, so neither placeholder values nor a pool
        broken by a worker death can contaminate the sensitivity indices.
        """
        n_total = len(outputs)
        recovered = list(outputs)
        missing = [i for i, output in enumerate(outputs) if output is None]
        if missing:
            logger.info("Retrying %d missing sample(s) in isolation...", len(missing))
        for done, idx in enumerate(missing, start=1):
            od = override_list[idx]
            recovered[idx] = self._result_with_retry(
                lambda od=od: self._run_sample_isolated(worker, od),
                max_attempts=_MAX_SAMPLE_RETRY_ATTEMPTS,
                label=f"Sobol simulation {idx + 1}/{n_total}",
            )
            _log_progress(done, len(missing))
        still_missing = [i for i, output in enumerate(recovered) if output is None]
        if still_missing:
            raise RuntimeError(
                f"Sobol simulations returned no result; {_describe_indices(still_missing)}"
            )
        return recovered

"""
OULAD comparative validation (Phase 3 of trait-based calibration).

Compares three scalar metrics of a calibrated SynthEd run with selected OULAD
modules. No distributions are compared.

Pipeline:
  1. Calibrate (Phase 2); the caller decides which modules the targets come from
  2. Run SynthEd with calibrated parameters
  3. Compare the output with the selected OULAD modules (this module)

Simulator seed separation and separation of OULAD enrollments are distinct.
Pass the calibration result to check the seeds and report the fitted modules.
"""

from __future__ import annotations

import logging
import math
import warnings
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from itertools import count, islice
from statistics import mean

from .oulad_targets import OuladTargets, extract_targets, sorted_selection
from ._calibration_seeds import require_disjoint
from ._seeds import checked_seeds
from ._sim_runner import require_metrics, run_simulation_with_overrides
from .trait_calibrator import CalibrationResult
from ..agents.persona import PersonaConfig

logger = logging.getLogger(__name__)

# Default module split: calibration vs validation
CALIBRATION_MODULES: frozenset[str] = frozenset({"BBB", "FFF", "DDD", "EEE", "AAA"})
VALIDATION_MODULES: frozenset[str] = frozenset({"CCC", "GGG"})


@dataclass(frozen=True)
class ValidationMetric:
    """A single validation comparison."""
    name: str
    synthed_value: float
    oulad_value: float
    error: float                  # signed difference, synthed_value - oulad_value
    relative_error: float | None  # |error| / |oulad_value|; None when oulad_value is 0
    passed: bool                  # within the tolerance of this check


class SeedIndependence(StrEnum):
    """Whether the validation seeds are disjoint from the calibration seeds."""

    VERIFIED = "verified"
    UNVERIFIED = "unverified"
    OVERLAP = "overlap"


class SeedOverlapError(ValueError):
    """A known overlap stops validation before any simulation can be graded."""

    seed_independence = SeedIndependence.OVERLAP


@dataclass(frozen=True)
class SeedComparison:
    """The three checks for one validation population."""

    seed: int
    metrics: tuple[ValidationMetric, ...]


@dataclass(frozen=True)
class ValidationReport:
    """Checks on the means of the seed-level quantities, with individual results."""
    metrics: tuple[ValidationMetric, ...]
    passed_count: int
    total_count: int
    pass_rate: float
    calibrated_params: dict[str, float]
    calibration_modules: frozenset[str] | None
    validation_modules: frozenset[str]
    n_students: int
    calibration_seeds: tuple[int, ...] | None = None
    seed_results: tuple[SeedComparison, ...] = ()
    seed_independence: SeedIndependence = SeedIndependence.UNVERIFIED

    @property
    def validation_seeds(self) -> tuple[int, ...]:
        return tuple(row.seed for row in self.seed_results)

    @property
    def calibration_modules_label(self) -> str:
        return ", ".join(sorted(self.calibration_modules)) if self.calibration_modules else "unknown"

    @property
    def grade(self) -> str:
        if self.pass_rate >= 0.80:
            return "A"
        if self.pass_rate >= 0.60:
            return "B"
        if self.pass_rate >= 0.40:
            return "C"
        return "D"


# ─────────────────────────────────────────────
# Thresholds for pass/fail
# ─────────────────────────────────────────────

# Assumption: the three tolerances are conventions of this package without an
# empirical source. They say how close a run must be to count as a pass, not how
# close the model is known to get.
_DROPOUT_RATE_TOLERANCE: float = 0.10        # |error| of at most 10 percentage points
_GPA_MEAN_TOLERANCE: float = 0.20            # relative error of at most 20%
_ENGAGEMENT_CV_TOLERANCE: float = 0.30       # relative error of at most 30%


def validate_against_oulad(
    calibrated_params: dict[str, float] | CalibrationResult,
    oulad_dir: str,
    n_students: int = 200,
    seed: int | None = None,
    validation_modules: frozenset[str] | None = None,
    *,
    validation_presentations: frozenset[str] | None = None,
    validation_seeds: tuple[int, ...] | None = None,
    calibration_seeds: tuple[int, ...] | None = None,
    reserved_seeds: tuple[int, ...] | None = None,
) -> ValidationReport:
    """
    Run calibrated SynthEd and compare against the selected OULAD modules.

    By default use the first three nonnegative seeds outside calibration.
    The overall grade uses the three checks on unrounded means across runs.

    A module or presentation split separates enrollments, not people: the same
    student can appear on both sides, so it does not make the samples
    independent.

    Args:
        calibrated_params: TraitCalibrator result, or a parameter dictionary
            without provenance. Only the full result can identify the modules.
        oulad_dir: Path to OULAD CSV directory.
        n_students: Population size for validation simulation.
        seed: Explicit single simulation seed. Cannot accompany validation_seeds.
        validation_seeds: Distinct seeds for repeated simulations.
        calibration_seeds: Complete fitting and selection history for a dictionary.
        reserved_seeds: Other cohorts to exclude, e.g. benchmark seeds. When
            history is incomplete, reserve all known seeds here and leave
            calibration_seeds unset to retain unverified status.
        validation_modules: OULAD modules to validate against. ``None`` uses
            ``VALIDATION_MODULES``; an empty set selects nothing.
        validation_presentations: OULAD presentations to validate against.
            ``None`` uses every presentation of the selected modules.

    Returns:
        ValidationReport with per-metric comparisons.

    Raises:
        ValueError: If the selection or the OULAD files are unusable (see
            ``extract_targets``), or if the OULAD mean GPA or engagement CV of the
            selection is 0, so that no relative error exists; raised before the
            simulation runs.
        UndefinedMetricError: If the simulation has no mean GPA or no mean
            engagement to compare (a ``ValueError``); no report is returned.
    """
    modules = None
    if isinstance(calibrated_params, CalibrationResult):
        recorded = calibrated_params.calibration_modules
        if recorded is not None:
            if not isinstance(recorded, (list, tuple)) or not all(
                isinstance(name, str) and name.strip() for name in recorded
            ):
                raise ValueError("calibration_modules must contain nonempty module names")
            modules = frozenset(recorded) or None
        if calibrated_params.calibration_seeds is not None:
            if calibration_seeds is not None:
                raise ValueError("calibration_seeds are already recorded on the calibration result")
            calibration_seeds = calibrated_params.calibration_seeds
        calibrated_params = calibrated_params.best_params

    if calibration_seeds is not None:
        calibration_seeds = checked_seeds(calibration_seeds, "calibration_seeds")
    reserved = () if reserved_seeds is None else checked_seeds(reserved_seeds, "reserved_seeds")
    require_disjoint(reserved, calibration_seeds or (), "reserved_seeds", "calibration_seeds")
    if seed is not None:
        if validation_seeds is not None:
            raise ValueError("supply either seed or validation_seeds")
        validation_seeds = (seed,)
    if validation_seeds is None:
        # Match the three replicates in validate_solution. Select seeds
        # before simulating, independently of any outcome.
        excluded = set(calibration_seeds or (42,)).union(reserved)
        validation_seeds = tuple(islice((s for s in count() if s not in excluded), 3))
    validation_seeds = checked_seeds(validation_seeds, "validation_seeds")
    require_disjoint(validation_seeds, reserved, "validation_seeds", "reserved_seeds")
    if calibration_seeds is not None:
        require_disjoint(validation_seeds, calibration_seeds, "validation_seeds", "calibration_seeds")
    else:
        warnings.warn(
            f"Calibration seeds unknown. Independence of validation_seeds={validation_seeds} "
            "is unverified. Pass the calibration result or supply calibration_seeds.",
            UserWarning, stacklevel=2,
        )
    val_modules = VALIDATION_MODULES if validation_modules is None else validation_modules

    # Extract targets of the selected OULAD modules
    oulad_targets = extract_targets(
        oulad_dir, modules=val_modules, presentations=validation_presentations,
    )
    val_modules = frozenset(oulad_targets.module_dropout_rates)
    logger.info(
        "Validation targets (modules %s, presentations %s): "
        "dropout=%.1f%%, GPA=%.3f, n=%d enrollments",
        sorted_selection(val_modules), sorted_selection(validation_presentations),
        oulad_targets.overall_dropout_rate * 100,
        oulad_targets.gpa_mean, oulad_targets.n_students,
    )

    for name, reference in (
        ("gpa_mean", oulad_targets.gpa_mean),
        ("engagement_cv", oulad_targets.engagement_cv),
    ):
        _require_reference(name, reference)

    default_config = PersonaConfig()
    observations = []
    seed_results = []
    for validation_seed in validation_seeds:
        metrics = run_simulation_with_overrides(
            calibrated_params, n_students, validation_seed, default_config,
        )
        names = ("dropout_rate", "mean_gpa", "mean_engagement", "std_engagement")
        context = f"the OULAD comparison (seed {validation_seed}, {n_students} students)"
        observed = require_metrics(metrics, names, context)
        for name, value in zip(names, observed, strict=True):
            if not math.isfinite(value):
                raise ValueError(f"{name} is non-finite in {context}")
        # Keep decimal boundaries intact through the CV and across-seed mean.
        # Even fmean([0.4, 0.4, 0.4]) can exceed the upper limit of 0.30 + 0.10.
        dropout, gpa, mean_eng, std_eng = (Fraction(str(v)) for v in observed)
        values = (dropout, gpa, std_eng / mean_eng if mean_eng > 0 else Fraction(0))
        observations.append(values)
        seed_results.append(SeedComparison(validation_seed, _checks(oulad_targets, *values)))

    means = (mean(column) for column in zip(*observations, strict=True))
    metrics_tuple = _checks(oulad_targets, *means)
    passed = sum(1 for m in metrics_tuple if m.passed)

    report = ValidationReport(
        metrics=metrics_tuple,
        passed_count=passed,
        total_count=len(metrics_tuple),
        pass_rate=passed / len(metrics_tuple),
        calibrated_params=dict(calibrated_params),
        calibration_modules=modules,
        validation_modules=val_modules,
        n_students=n_students,
        calibration_seeds=calibration_seeds,
        seed_results=tuple(seed_results),
        seed_independence=(
            SeedIndependence.VERIFIED if calibration_seeds is not None else SeedIndependence.UNVERIFIED
        ),
    )

    logger.info(
        "Validation: %d/%d passed (grade %s), calibration modules %r, validation seeds %s, seed independence %s",
        report.passed_count, report.total_count, report.grade,
        report.calibration_modules_label, report.validation_seeds, report.seed_independence,
    )
    for m in metrics_tuple:
        status = "PASS" if m.passed else "FAIL"
        relative = "n/a" if m.relative_error is None else f"{m.relative_error * 100:.1f}%"
        logger.info(
            "  [%s] %s: synthed=%.4f, oulad=%.4f, diff=%+.4f, rel_err=%s",
            status, m.name, m.synthed_value, m.oulad_value, m.error, relative,
        )

    return report


def _checks(
    targets: OuladTargets, dropout: Fraction, gpa: Fraction, engagement_cv: Fraction,
) -> tuple[ValidationMetric, ...]:
    """Apply identical checks to individual observations and the aggregate."""
    return (
        _compare("dropout_rate", dropout, targets.overall_dropout_rate, _DROPOUT_RATE_TOLERANCE, absolute=True),
        _compare("gpa_mean", gpa, targets.gpa_mean, _GPA_MEAN_TOLERANCE),
        _compare("engagement_cv", engagement_cv, targets.engagement_cv, _ENGAGEMENT_CV_TOLERANCE),
    )


def _require_reference(name: str, reference: float) -> None:
    """Reject a reference value of 0 for a check with a relative tolerance."""
    if reference == 0:
        raise ValueError(
            f"{name}: the OULAD reference value is 0, so a relative error cannot be computed"
        )


def _compare(
    name: str,
    synthed: float | Fraction,
    oulad: float,
    tolerance: float,
    absolute: bool = False,
) -> ValidationMetric:
    """Compare a single metric with its tolerance.

    ``absolute=True`` passes on ``|error| <= tolerance``; otherwise on
    ``|error| / |oulad| <= tolerance``, which needs a non-zero ``oulad``.
    """
    reference = Fraction(str(oulad))
    limit = Fraction(str(tolerance))
    if not absolute:
        _require_reference(name, oulad)
        limit *= abs(reference)
    observed = synthed if isinstance(synthed, Fraction) else Fraction(str(synthed))
    passed = abs(observed - reference) <= limit

    synthed = float(synthed)
    error = synthed - oulad
    rel_error = abs(error / oulad) if oulad != 0 else None

    return ValidationMetric(
        name=name,
        synthed_value=round(synthed, 4),
        oulad_value=round(oulad, 4),
        error=round(error, 4),
        relative_error=None if rel_error is None else round(rel_error, 4),
        passed=passed,
    )

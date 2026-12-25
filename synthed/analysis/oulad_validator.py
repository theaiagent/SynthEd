"""
OULAD comparative validation (Phase 3 of trait-based calibration).

Compares three scalar metrics of a calibrated SynthEd run with selected OULAD
modules. No distributions are compared.

Pipeline:
  1. Calibrate (Phase 2); the caller decides which modules the targets come from
  2. Run SynthEd with calibrated parameters
  3. Compare the output with the selected OULAD modules (this module)

Only the OULAD side can be held out. With the default n_students and seed, step 2
replays the simulation that TraitCalibrator selected.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from .oulad_targets import extract_targets, sorted_selection
from ._sim_runner import require_metrics, run_simulation_with_overrides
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


@dataclass(frozen=True)
class ValidationReport:
    """Comparison of a calibrated SynthEd run with the selected OULAD modules.

    ``calibration_modules`` is always the constant ``CALIBRATION_MODULES``; it does not
    record which modules the calibration targets came from.
    """
    metrics: tuple[ValidationMetric, ...]
    passed_count: int
    total_count: int
    pass_rate: float
    calibrated_params: dict[str, float]
    calibration_modules: frozenset[str]
    validation_modules: frozenset[str]
    n_students: int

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
    calibrated_params: dict[str, float],
    oulad_dir: str,
    n_students: int = 200,
    seed: int = 42,
    validation_modules: frozenset[str] | None = None,
    *,
    validation_presentations: frozenset[str] | None = None,
) -> ValidationReport:
    """
    Run calibrated SynthEd and compare against the selected OULAD modules.

    The defaults ``n_students=200`` and ``seed=42`` are those of ``TraitCalibrator``, so
    a default call replays the selected calibration trial. Pass a seed that was not
    used in calibration.

    A module or presentation split separates enrollments, not people: the same
    student can appear on both sides, so it does not make the samples
    independent.

    Args:
        calibrated_params: Optimized parameter dict from TraitCalibrator.
        oulad_dir: Path to OULAD CSV directory.
        n_students: Population size for validation simulation.
        seed: RNG seed.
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
    val_modules = VALIDATION_MODULES if validation_modules is None else validation_modules

    # Extract targets of the selected OULAD modules
    oulad_targets = extract_targets(
        oulad_dir, modules=val_modules, presentations=validation_presentations,
    )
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

    # Run SynthEd with calibrated parameters
    default_config = PersonaConfig()
    metrics = run_simulation_with_overrides(
        calibrated_params, n_students, seed, default_config,
    )

    synthed_dropout = metrics["dropout_rate"]
    synthed_gpa, synthed_mean_eng, synthed_std_eng = require_metrics(
        metrics, ("mean_gpa", "mean_engagement", "std_engagement"),
        f"the OULAD comparison (seed {seed}, {n_students} students)",
    )
    synthed_cv = synthed_std_eng / synthed_mean_eng if synthed_mean_eng > 0 else 0.0

    # Build validation metrics
    validation_metrics: list[ValidationMetric] = []

    # Dropout rate
    validation_metrics.append(_compare(
        "dropout_rate", synthed_dropout, oulad_targets.overall_dropout_rate,
        _DROPOUT_RATE_TOLERANCE, absolute=True,
    ))

    # GPA mean
    validation_metrics.append(_compare(
        "gpa_mean", synthed_gpa, oulad_targets.gpa_mean,
        _GPA_MEAN_TOLERANCE,
    ))

    # Engagement CV (scale-independent)
    validation_metrics.append(_compare(
        "engagement_cv", synthed_cv, oulad_targets.engagement_cv,
        _ENGAGEMENT_CV_TOLERANCE,
    ))

    metrics_tuple = tuple(validation_metrics)
    passed = sum(1 for m in metrics_tuple if m.passed)

    report = ValidationReport(
        metrics=metrics_tuple,
        passed_count=passed,
        total_count=len(metrics_tuple),
        pass_rate=passed / len(metrics_tuple),
        calibrated_params=calibrated_params,
        calibration_modules=CALIBRATION_MODULES,
        validation_modules=val_modules,
        n_students=n_students,
    )

    logger.info(
        "Validation: %d/%d passed (grade %s)",
        report.passed_count, report.total_count, report.grade,
    )
    for m in metrics_tuple:
        status = "PASS" if m.passed else "FAIL"
        relative = "n/a" if m.relative_error is None else f"{m.relative_error * 100:.1f}%"
        logger.info(
            "  [%s] %s: synthed=%.4f, oulad=%.4f, diff=%+.4f, rel_err=%s",
            status, m.name, m.synthed_value, m.oulad_value, m.error, relative,
        )

    return report


def _require_reference(name: str, reference: float) -> None:
    """Reject a reference value of 0 for a check with a relative tolerance."""
    if reference == 0:
        raise ValueError(
            f"{name}: the OULAD reference value is 0, so a relative error cannot be computed"
        )


def _compare(
    name: str,
    synthed: float,
    oulad: float,
    tolerance: float,
    absolute: bool = False,
) -> ValidationMetric:
    """Compare a single metric with its tolerance.

    ``absolute=True`` passes on ``|error| <= tolerance``; otherwise on
    ``|error| / |oulad| <= tolerance``, which needs a non-zero ``oulad``.
    """
    error = synthed - oulad
    if not absolute:
        _require_reference(name, oulad)
    rel_error = abs(error / oulad) if oulad != 0 else None
    passed = (abs(error) if absolute else rel_error) <= tolerance

    return ValidationMetric(
        name=name,
        synthed_value=round(synthed, 4),
        oulad_value=round(oulad, 4),
        error=round(error, 4),
        relative_error=None if rel_error is None else round(rel_error, 4),
        passed=passed,
    )

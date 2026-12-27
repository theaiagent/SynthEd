"""
Shared simulation runner for Sobol and trait calibration analyses.

Encapsulates the common pattern: build PersonaConfig with overrides,
create a fresh SynthEdPipeline, apply engine/theory overrides, run,
and extract metrics. Used by both SobolAnalyzer and TraitCalibrator.
"""

from __future__ import annotations

import logging
import math
import shutil
import tempfile
from dataclasses import fields, replace

from ..agents.persona import PersonaConfig
from ..pipeline import SynthEdPipeline
from ..pipeline_config import PipelineConfig
from ..simulation.engine_config import EngineConfig, check_engine_field
from ..simulation.grading import GradingConfig
from ..simulation.institutional import InstitutionalConfig
from .parameter_constraints import validate_theory_values

logger = logging.getLogger(__name__)

# Cached field name sets for override validation
_ENGINE_FIELDS: frozenset[str] = frozenset(f.name for f in fields(EngineConfig))
_INST_FIELDS: frozenset[str] = frozenset(f.name for f in fields(InstitutionalConfig))

# Theory module alias → SimulationEngine attribute name
MODULE_ALIASES: dict[str, str] = {
    "tinto": "tinto",
    "bean": "bean_metzner",
    "kember": "kember",
    "baulke": "baulke",
    "sdt": "sdt",
    "rovai": "rovai",
    "garrison": "garrison",
    "gonzalez": "gonzalez",
    "moore": "moore",
    "epstein": "epstein_axtell",
}

_ASSIGN_QUALITY_WEIGHTS = (
    "_ASSIGN_GPA_WEIGHT", "_ASSIGN_ENG_WEIGHT", "_ASSIGN_EFFICACY_WEIGHT",
    "_ASSIGN_READING_WEIGHT", "_ASSIGN_NOISE_WEIGHT",
)
_EXAM_QUALITY_WEIGHTS = (
    "_EXAM_GPA_WEIGHT", "_EXAM_ENG_WEIGHT", "_EXAM_EFFICACY_WEIGHT",
    "_EXAM_REG_WEIGHT", "_EXAM_READING_WEIGHT", "_EXAM_NOISE_WEIGHT",
)
_ASSIGN_SUBMIT_WEIGHTS = (
    "_ASSIGN_SUBMIT_BASE", "_ASSIGN_SUBMIT_REG_WEIGHT",
    "_ASSIGN_SUBMIT_TIME_WEIGHT", "_ASSIGN_SUBMIT_CONSC_WEIGHT",
)


class UndefinedMetricError(ValueError):
    """Raised when a consumer needs a summary metric that the run does not define.

    A mean over no observations has no value: mean engagement when every
    student withdrew, mean GPA when no student has a graded item. It is not 0.
    Re-running the same seeded simulation gives the same result.
    """


def require_metrics(
    metrics: dict[str, float | None], names: tuple[str, ...], context: str,
) -> tuple[float, ...]:
    """Return the named metrics, or raise when one of them is undefined.

    Args:
        metrics: Result of :func:`run_simulation_with_overrides`.
        names: Metrics the caller is about to compute with.
        context: Where the values are needed, for the message.

    Raises:
        UndefinedMetricError: Naming every undefined metric and the context.
    """
    undefined = [name for name in names if metrics[name] is None]
    if undefined:
        raise UndefinedMetricError(
            f"{', '.join(undefined)} undefined in {context}: the run has no "
            f"observation to average (no retained student, or no graded item)"
        )
    return tuple(metrics[name] for name in names)


def _extract_metrics(summary: dict) -> dict[str, float | None]:
    """Extract standard metrics from a pipeline simulation_summary dict.

    A mean or deviation that the summary reports as ``None`` stays ``None``:
    it must not enter an analysis as an observed 0.0.
    """
    def optional(key: str) -> float | None:
        value = summary[key]
        return None if value is None else float(value)

    enrollments = summary["course_outcomes"]["total"]
    return {
        "dropout_rate": summary["dropout_rate"],
        # Over retained students; None when every student withdrew.
        "mean_engagement": optional("mean_final_engagement"),
        "std_engagement": optional("std_final_engagement"),
        # Over students with a graded item; None when there is none.
        "mean_gpa": optional("mean_final_gpa"),
        # Per course enrollment; None when no enrollment has an outcome.
        "course_pass_rate": enrollments["pass_rate"],
        "course_distinction_rate": enrollments["distinction_rate"],
        "course_fail_rate": enrollments["fail_rate"],
    }


def run_simulation_with_overrides(
    overrides: dict[str, float],
    n_students: int,
    seed: int,
    default_config: PersonaConfig,
    calibration_mode: bool = False,
) -> dict[str, float | None]:
    """
    Run a single SynthEd simulation with parameter overrides.

    Creates a fresh pipeline per call — instance-level attribute shadows
    do not persist across calls, ensuring isolation.

    Args:
        overrides: Parameter overrides keyed by "prefix.attr" names.
        n_students: Population size for the simulation.
        seed: RNG seed for reproducibility.
        default_config: Base PersonaConfig to apply config overrides onto.

    Returns:
        Dict with keys: dropout_rate, mean_engagement, mean_gpa, std_engagement,
        course_pass_rate, course_distinction_rate, course_fail_rate. The three rates
        are shares of course enrollments, or None when no enrollment has an outcome.
        mean_engagement and std_engagement are None when no student is retained,
        and mean_gpa is None when no student has a graded item; use
        :func:`require_metrics` before computing with them.

    Raises:
        ValueError: Before the simulation starts, if a value is invalid for its
            configuration class, if a theory constant gets something other than a finite
            real number, if paired theory limits are out of order, or if a theory name
            is not a numeric constant.
    """
    validate_theory_values(overrides)
    config_overrides: dict[str, float] = {}
    engine_overrides: dict[str, float] = {}
    theory_overrides: dict[str, dict[str, float]] = {}
    inst_overrides: dict[str, float] = {}
    grading_overrides: dict[str, float] = {}

    model_enrollment = overrides.get("model_enrollment", True)
    if not isinstance(model_enrollment, bool):
        raise ValueError("model_enrollment must be a boolean")
    for key, value in overrides.items():
        if key.rsplit(".", 1)[-1] == "model_enrollment":
            if key != "model_enrollment":
                raise ValueError("Use model_enrollment without a prefix")
            continue
        prefix, _, attr = key.partition(".")
        if prefix == "config":
            config_overrides[attr] = value
        elif prefix == "engine":
            engine_overrides[attr] = value
        elif prefix == "inst":
            inst_overrides[attr] = value
        elif prefix == "grading":
            grading_overrides[attr] = value
        else:
            theory_overrides.setdefault(prefix, {})[attr] = value

    config = _build_config(default_config, config_overrides)
    if inst_overrides:
        filtered_inst = {}
        for attr in inst_overrides:
            if attr in _INST_FIELDS:
                filtered_inst[attr] = inst_overrides[attr]
            else:
                logger.warning("inst override '%s' not in InstitutionalConfig — ignored", attr)
        inst_config = replace(InstitutionalConfig(), **filtered_inst) if filtered_inst else None
    else:
        inst_config = None
    if grading_overrides:
        _grading_fields = {f.name for f in fields(GradingConfig)}
        for attr in grading_overrides:
            if attr not in _grading_fields:
                logger.warning("grading override '%s' not in GradingConfig — ignored", attr)
        filtered_grading = {k: v for k, v in grading_overrides.items() if k in _grading_fields}
        # Ensure distinction > pass when both are sampled independently
        if "pass_threshold" in filtered_grading and "distinction_threshold" in filtered_grading:
            lo, hi = sorted([filtered_grading["pass_threshold"], filtered_grading["distinction_threshold"]])
            filtered_grading["pass_threshold"] = lo
            filtered_grading["distinction_threshold"] = hi
        grading_config = replace(GradingConfig(), **filtered_grading) if filtered_grading else None
    else:
        grading_config = None

    def pipeline_config(output_dir: str | None) -> PipelineConfig:
        """Configuration of this run; an override block that was not given keeps its defaults."""
        return PipelineConfig(
            persona_config=config,
            model_enrollment=model_enrollment,
            institutional_config=inst_config or InstitutionalConfig(),
            grading_config=grading_config or GradingConfig(),
            seed=seed,
            output_dir=output_dir,
        )

    if calibration_mode:
        pipeline = SynthEdPipeline(config=pipeline_config(None), _calibration_mode=True)
        _apply_engine_overrides(pipeline, engine_overrides, theory_overrides)
        report = pipeline.run(n_students=n_students)

        return _extract_metrics(report["simulation_summary"])

    tmp_dir = tempfile.mkdtemp(prefix="synthed_analysis_")
    try:
        pipeline = SynthEdPipeline(config=pipeline_config(tmp_dir), _calibration_mode=False)
        _apply_engine_overrides(pipeline, engine_overrides, theory_overrides)
        report = pipeline.run(n_students=n_students)

        return _extract_metrics(report["simulation_summary"])
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _build_config(
    default_config: PersonaConfig,
    overrides: dict[str, float],
) -> PersonaConfig:
    """Create PersonaConfig with overrides via dataclasses.replace()."""
    valid = {f.name for f in fields(PersonaConfig)}
    filtered = {}
    for attr, value in overrides.items():
        if attr in valid:
            filtered[attr] = value
        else:
            logger.warning("config override '%s' not in PersonaConfig — ignored", attr)
    return replace(default_config, **filtered)


def _normalize_weight_group(
    overrides: dict[str, float],
    current_cfg,
    group: tuple[str, ...],
    target_sum: float = 1.0,
    cap_only: bool = False,
) -> None:
    """Normalize a constrained weight group in-place after Sobol sampling.

    Sobol analysis samples parameters independently, which can violate
    sum constraints on weight groups. For equality constraints (sum == 1.0),
    always normalize. For inequality constraints (sum <= 1.0), set
    cap_only=True to only scale down when the sum exceeds the target.
    """
    if not any(name in overrides for name in group):
        return
    weights = {name: overrides.get(name, getattr(current_cfg, name)) for name in group}
    total = sum(weights.values())
    if total <= 0:
        return
    if cap_only:
        if total <= target_sum or math.isclose(total, target_sum, rel_tol=1e-9):
            return
    elif math.isclose(total, target_sum, rel_tol=1e-9):
        return
    scale = target_sum / total
    for name in group:
        overrides[name] = weights[name] * scale


def _apply_engine_overrides(
    pipeline: SynthEdPipeline,
    engine_overrides: dict[str, float],
    theory_overrides: dict[str, dict[str, float]],
) -> None:
    """
    Apply parameter overrides to the pipeline's engine and theory modules.

    Engine constants live in a frozen ``EngineConfig`` on ``engine.cfg``.
    Overrides are applied via ``dataclasses.replace()`` — the engine object
    itself is mutable, so reassigning ``engine.cfg`` is safe.
    """
    engine = pipeline.engine

    if engine_overrides:
        filtered = {}
        for attr, value in engine_overrides.items():
            if attr in _ENGINE_FIELDS:
                # Before the weights are rescaled, so the message shows the given value.
                check_engine_field(attr, value)
                filtered[attr] = value
            else:
                logger.warning("engine override '%s' not in EngineConfig — ignored", attr)
        if filtered:
            # Normalize constrained weight groups (Sobol/NSGA-II sample independently)
            _normalize_weight_group(filtered, engine.cfg, _ASSIGN_QUALITY_WEIGHTS)
            _normalize_weight_group(filtered, engine.cfg, _EXAM_QUALITY_WEIGHTS)
            _normalize_weight_group(
                filtered, engine.cfg, _ASSIGN_SUBMIT_WEIGHTS, cap_only=True
            )
            engine.cfg = replace(engine.cfg, **filtered)

    for module_alias, attrs in theory_overrides.items():
        engine_attr = MODULE_ALIASES.get(module_alias)
        if engine_attr is None:
            logger.warning("Unknown theory module alias: %s", module_alias)
            continue
        module = getattr(engine, engine_attr)
        for attr, value in attrs.items():
            if attr.startswith("__") or not hasattr(module, attr):
                logger.warning(
                    "theory override '%s.%s' not a known attribute — ignored",
                    module_alias, attr,
                )
                continue
            setattr(module, attr, value)

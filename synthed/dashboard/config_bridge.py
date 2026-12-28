"""Bridge between frozen config dataclasses and mutable UI reactive values."""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Any

from ..agents.education import education_plan
from ..agents.population_moments import (
    HIGH_RISK_STRESS_MEAN,
    LOW_DROPOUT_SELF_MEAN,
    LOW_DROPOUT_SELF_STD,
    LOW_DROPOUT_STRESS_MEAN,
)
from ..pipeline_config import PipelineConfig, persona_from_settings
from ..simulation.engine_config import EngineConfig
from ..simulation.enrollment import EnrollmentConfig
from ..simulation.grading import GradingConfig
from ..simulation.institutional import InstitutionalConfig


# ── Security constants ──

MAX_IMPORT_SIZE_BYTES: int = 512 * 1024  # 512 KB
MAX_N_STUDENTS: int = 10_000
MAX_SEMESTERS = 8  # Existing dashboard control limit.
ENROLLMENT_INPUTS = ("return_threshold", "removal_after")


# Numeric controls preserve all digits of the recorded population targets.
POPULATION_INPUTS = (
    "persona_self_regulation_mean",
    "persona_self_regulation_std",
    "persona_financial_stress_mean",
)


# ── Metadata: field descriptions + warnings ──

FIELD_DESCRIPTIONS: dict[str, str] = {
    # PersonaConfig
    "age_range": "Min/max age for generated student population",
    "employment_rate": "Fraction of population that is employed (Beta distribution gate)",
    "has_family_rate": "Fraction of population with family responsibilities",
    "financial_stress_mean": "Population mean of recorded financial stress, strictly between 0 and 1",
    "prior_gpa_mean": "Population mean prior GPA [0-4]",
    "prior_gpa_std": "Standard deviation of prior GPA",
    "digital_literacy_mean": "Population mean digital literacy [0-1]",
    "digital_literacy_std": "Standard deviation of digital literacy",
    "self_regulation_mean": "Population mean of recorded self-regulation [0.05–0.95]",
    "self_regulation_std": "Population standard deviation of recorded self-regulation. Its limits depend on the mean.",
    "dropout_base_rate": "Base dropout probability — calibrated via CalibrationMap",
    "unavoidable_withdrawal_rate": "Per-semester probability of forced withdrawal (illness, emergency)",
    "disability_rate": "Fraction of population with disabilities (Rovai accessibility)",
    "generate_names": "Generate culturally diverse names for personas",
    # InstitutionalConfig
    "instructional_design_quality": "Quality of instructional design [0=poor, 1=excellent]",
    "teaching_presence_baseline": "Baseline teaching presence level [0-1]",
    "support_services_quality": "Student support quality — scales 13 Baulke dropout thresholds",
    "technology_quality": "LMS and technology infrastructure quality [0-1]",
    "curriculum_flexibility": "Degree of curriculum flexibility [0-1]",
    # GradingConfig
    "assessment_mode": "Assessment mode: mixed, exam_only, or continuous",
    "midterm_weight": "Weight of midterm in the course grade [0-1]",
    "final_weight": "Weight of final in the course grade [0-1]",
    "grading_method": "Grading method: absolute or relative (t-score)",
    "grade_floor": "Minimum possible grade (transcript floor) [0-1]",
    "pass_threshold": "Lowest grade to pass in absolute grading [0-1]. Must be < distinction_threshold",
    "distinction_threshold": "Lowest grade for distinction in absolute grading [0-1]. Must be > pass_threshold",
    "dual_hurdle": "Require passing both components separately",
    "exam_eligibility_threshold": "Minimum coursework score for exam eligibility",
    "late_penalty": "Per-instance late submission penalty [0-1]",
    "relative_cutoff_table": "T-score cut-offs [0-100] by class mean, used by relative grading",
    "missing_policy": "Missing assignment policy: zero or redistribute",
    # Pipeline
    "seed": "Random seed for reproducibility",
    "n_semesters": "Number of semesters to simulate",
    "model_enrollment": "Include missed registrations, returns and removals. On by default.",
    "return_threshold": "Return requires cost-benefit strictly above this value after a semester away.",
    "removal_after": "Consecutive missed registrations before removal, including the first miss.",
    "output_dir": "Directory for CSV output files",
    "export_oulad": "Export in OULAD 7-table format",
    "cost_threshold": "LLM cost confirmation threshold ($)",
}

FIELD_WARNINGS: dict[str, tuple[str, Any]] = {
    "dropout_base_rate": ("High dropout rate (>0.9) may produce unrealistic populations", 0.9),
    "disability_rate": ("High disability rate (>0.5) is unusual", 0.5),
    "unavoidable_withdrawal_rate": ("Rate >0.02 means >2% forced withdrawal per semester", 0.02),
}

# Distribution fields that must sum to 1.0
DISTRIBUTION_FIELDS: dict[str, str] = {
    "gender_distribution": "Gender",
    "motivation_levels": "Motivation",
    "socioeconomic_distribution": "Socioeconomic",
    "prior_education_distribution": "Prior Education",
    "device_distribution": "Device",
    "goal_orientation_distribution": "Goal Orientation",
    "learning_style_distribution": "Learning Style",
}


def config_to_dict(config: PipelineConfig) -> dict[str, Any]:
    """Flatten PipelineConfig into a dict of scalar/dict values for UI binding."""
    result: dict[str, Any] = {}

    # Pipeline scalars
    result["seed"] = config.seed
    result["n_semesters"] = config.n_semesters
    result["model_enrollment"] = config.model_enrollment
    for key in ENROLLMENT_INPUTS:
        result[key] = getattr(config.enrollment_config, key)
    result["output_dir"] = config.output_dir or "./output"
    result["export_oulad"] = config.export_oulad
    result["cost_threshold"] = config.cost_threshold

    # PersonaConfig
    pc = config.persona_config
    for f in fields(pc):
        result[f"persona_{f.name}"] = getattr(pc, f.name)

    # InstitutionalConfig
    ic = config.institutional_config
    for f in fields(ic):
        result[f"inst_{f.name}"] = getattr(ic, f.name)

    # GradingConfig
    gc = config.grading_config
    for f in fields(gc):
        result[f"grading_{f.name}"] = getattr(gc, f.name)

    # EngineConfig
    ec = config.engine_config
    for f in fields(ec):
        result[f"engine_{f.name}"] = getattr(ec, f.name)

    return result


def dict_to_config(values: dict[str, Any], *, base_config: PipelineConfig | None = None) -> PipelineConfig:
    """Overlay edits on the saved experiment, including its non-widget settings."""
    persona_kwargs = {}
    inst_kwargs = {}
    grading_kwargs = {}
    engine_kwargs = {}
    pipeline_kwargs = {}

    for key, val in values.items():
        if key.startswith("persona_"):
            persona_kwargs[key.removeprefix("persona_")] = val
        elif key.startswith("inst_"):
            inst_kwargs[key.removeprefix("inst_")] = val
        elif key.startswith("grading_"):
            grading_kwargs[key.removeprefix("grading_")] = val
        elif key.startswith("engine_"):
            engine_kwargs[key.removeprefix("engine_")] = val
        elif key in ("seed", "n_semesters", "model_enrollment", "target_dropout_range",
                     "output_dir", "export_oulad", "cost_threshold"):
            pipeline_kwargs[key] = val

    if base_config is not None:
        return replace(
            base_config,
            persona_config=replace(base_config.persona_config, **persona_kwargs),
            institutional_config=replace(base_config.institutional_config, **inst_kwargs),
            grading_config=replace(base_config.grading_config, **grading_kwargs),
            engine_config=replace(base_config.engine_config, **engine_kwargs),
            enrollment_config=replace(base_config.enrollment_config, **{
                k: values[k] for k in ENROLLMENT_INPUTS if k in values
            }),
            **pipeline_kwargs,
        )

    pc = persona_from_settings(persona_kwargs)
    ic = InstitutionalConfig(**inst_kwargs)
    gc = GradingConfig(**grading_kwargs)
    ec = EngineConfig(**engine_kwargs)

    return PipelineConfig(
        persona_config=pc,
        institutional_config=ic,
        grading_config=gc,
        engine_config=ec,
        enrollment_config=enrollment_from_values(values),
        **pipeline_kwargs,
    )


def enrollment_from_values(values: dict[str, Any]) -> EnrollmentConfig:
    """Apply institution-specific rules, including when saved with the switch off."""
    return EnrollmentConfig(**{k: values[k] for k in ENROLLMENT_INPUTS if k in values})


class DashboardRunError(ValueError):
    """A run control cannot accept the supplied value."""


def validate_dashboard_run(semesters: object, seed: object) -> None:
    """Enforce the existing form limits before updating controls or simulating."""
    if not isinstance(semesters, int) or isinstance(semesters, bool) or not 1 <= semesters <= MAX_SEMESTERS:
        raise DashboardRunError(f"Dashboard n_semesters must be an integer from 1 to {MAX_SEMESTERS}")
    if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
        raise DashboardRunError("Dashboard seed must be a nonnegative integer")


def validate_dashboard_target(config: PipelineConfig) -> None:
    """Check the saved target against the curve for the selected enrollment mode."""
    if config.target_dropout_range is None:
        return
    from ..calibration import CalibrationMap, LEGACY_CALIBRATION_DATA

    curve = CalibrationMap() if config.model_enrollment else CalibrationMap(LEGACY_CALIBRATION_DATA)
    try:
        curve.estimate_from_range(config.target_dropout_range, config.n_semesters)
    except ValueError as exc:
        raise DashboardRunError(f"Cannot apply target_dropout_range. {exc}") from exc


def dashboard_config_from_dict(data: dict[str, Any]) -> PipelineConfig:
    """Decode a saved config, including legacy flat values for offline migration."""
    if data.get("__bridge_fallback") is True:
        for key in ("persona_config", "enrollment_config"):
            if key in data:
                raise ValueError(f"Flat dashboard settings cannot contain nested {key}")
        flat = {"model_enrollment": False, **data}
        if isinstance(flat.get("target_dropout_range"), list):
            flat["target_dropout_range"] = tuple(flat["target_dropout_range"])
        config = dict_to_config(flat)
    else:
        config = PipelineConfig.from_dict(data)
    validate_dashboard_run(config.n_semesters, config.seed)
    validate_dashboard_target(config)
    persona = config.persona_config
    education_plan(persona.age_range, persona.prior_education_distribution)
    return config


def _strip_prefix(field_name: str) -> str:
    """Strip config prefix: persona_employment_rate → employment_rate."""
    for prefix in ("persona_", "inst_", "grading_", "engine_"):
        if field_name.startswith(prefix):
            return field_name[len(prefix):]
    return field_name


def get_description(field_name: str) -> str:
    """Get human-readable description for a parameter."""
    clean = _strip_prefix(field_name)
    return FIELD_DESCRIPTIONS.get(clean, "")


def check_warning(field_name: str, value: Any) -> str | None:
    """Check if a field value triggers a warning. Returns warning text or None."""
    clean = _strip_prefix(field_name)
    entry = FIELD_WARNINGS.get(clean)
    if entry is None:
        return None
    msg, threshold = entry
    try:
        if float(value) > float(threshold):
            return msg
    except (TypeError, ValueError):
        pass
    return None


def normalize_distribution(dist: dict[str, float], changed_key: str) -> dict[str, float]:
    """Auto-normalize a probability distribution after one value changes.

    Adjusts all keys except changed_key proportionally so the total sums to 1.0.
    """
    changed_val = dist[changed_key]
    changed_val = max(0.0, min(1.0, changed_val))
    remaining = 1.0 - changed_val
    other_keys = [k for k in dist if k != changed_key]
    other_sum = sum(dist[k] for k in other_keys)

    result = {changed_key: round(changed_val, 4)}
    if other_sum > 0 and remaining > 0:
        scale = remaining / other_sum
        for k in other_keys:
            result[k] = round(dist[k] * scale, 4)
    else:
        equal_share = round(remaining / max(len(other_keys), 1), 4)
        for k in other_keys:
            result[k] = equal_share

    # Fix rounding to exactly 1.0
    diff = 1.0 - sum(result.values())
    if abs(diff) > 1e-6:
        first_other = other_keys[0] if other_keys else changed_key
        result[first_other] = round(result[first_other] + diff, 4)

    return result


def validate_output_dir(output_dir: str) -> str:
    """Validate output_dir is safe — no path traversal, stays under CWD.

    Returns the resolved path string if valid, raises ValueError otherwise.
    """
    # Windows may contact a server while resolving UNC or device paths.
    if os.fspath(output_dir).replace("\\", "/").startswith(("//", "/??/")):
        raise ValueError("output_dir must be a local path within the working directory")
    try:
        resolved = Path(output_dir).resolve()
        cwd = Path.cwd().resolve()
    except (OSError, RuntimeError) as exc:
        raise ValueError("output_dir could not be resolved") from exc
    try:
        resolved.relative_to(cwd)
    except ValueError:
        raise ValueError("output_dir must be within the working directory")
    for component in (resolved, *resolved.parents):
        if component == cwd:
            break
        if component.exists() and not component.is_dir():
            raise ValueError("output_dir and each existing parent must be directories")
    return str(resolved)


@dataclass(frozen=True)
class InputUpdate:
    """One fully validated widget change."""

    input_id: str
    kind: str
    value: Any


@dataclass(frozen=True)
class DashboardImport:
    """Complete transaction prepared before changing any controls."""

    config: PipelineConfig
    updates: tuple[InputUpdate, ...]
    readonly_fields: tuple[str, ...]


@dataclass(frozen=True)
class Binding:
    """One source for widget construction and import precision checks."""

    kind: str
    minimum: float | None = None
    maximum: float | None = None
    step: float | str | None = None
    choices: tuple[str, ...] = ()

    def options(self) -> dict[str, Any]:
        """Return only the arguments meaningful to this control."""
        options: dict[str, Any] = {"min": self.minimum, "max": self.maximum, "step": self.step}
        if self.choices:
            options["choices"] = {k: k.replace("_", " ").title() for k in self.choices}
        return {k: v for k, v in options.items() if v is not None}

    def validate(self, key: str, value: Any) -> None:
        """Reject controls the browser would truncate or coerce."""
        if self.kind == "checkbox":
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be a boolean")
        elif self.kind == "select":
            if value not in self.choices:
                raise ValueError(f"{key} must be one of {self.choices}")
        elif self.kind == "text":
            if not isinstance(value, str) or not value.strip() or any(c in value for c in "\r\n\0"):
                raise ValueError(f"{key} requires a nonempty single line of text")
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{key} requires a finite number")
            if self.minimum is not None and value < self.minimum:
                raise ValueError(f"{key} must be at least {self.minimum}")
            if self.maximum is not None and value > self.maximum:
                raise ValueError(f"{key} must be at most {self.maximum}")
            # JS Number cannot preserve every larger integer.
            if abs(value) > 2**53 - 1:
                raise ValueError(f"{key} exceeds the browser's safe integer range")
            if isinstance(self.step, (int, float)):
                offset = value - (self.minimum or 0)
                if not widget_matches(offset, round(offset / self.step) * self.step):
                    raise ValueError(f"{key} cannot be represented at step {self.step}")


# UI representation only. No model or validation threshold uses this tolerance.
_UI_ABS_TOL = 1e-9
HURDLES = ("midterm", "final")


def widget_matches(expected: Any, observed: Any) -> bool:
    """Compare browser echoes, distinguishing a boolean from a number."""
    if isinstance(expected, bool) or isinstance(observed, bool):
        return expected is observed
    if isinstance(expected, (float, int)) and isinstance(observed, (float, int)):
        return math.isclose(expected, observed, rel_tol=0, abs_tol=_UI_ABS_TOL)
    return expected == observed


def _scalar_bindings() -> dict[str, Binding]:
    """Declare the configuration widgets apart from maps and paired editors."""
    common_slider = Binding("slider", 0, 1, 0.01)
    return {
        "seed": Binding("numeric", 0, step=1),
        "n_semesters": Binding("numeric", 1, MAX_SEMESTERS, 1),
        "return_threshold": Binding("numeric", 0, 1, "any"),
        "removal_after": Binding("numeric", 1, step=1),
        "output_dir": Binding("text"),
        **{key: Binding("checkbox") for key in (
            "export_oulad", "model_enrollment", "persona_generate_names", "grading_dual_hurdle",
        )},
        "persona_prior_gpa_mean": Binding("numeric", 0, 4, 0.1),
        "persona_prior_gpa_std": Binding("numeric", 0, 2, 0.1),
        "persona_financial_stress_mean": Binding("numeric", 0, 1, "any"),
        "persona_self_regulation_mean": Binding("numeric", 0.05, 0.95, "any"),
        "persona_self_regulation_std": Binding("numeric", 0, 0.45, "any"),
        "persona_dropout_base_rate": Binding("slider", 0.01, 1, 0.01),
        "persona_unavoidable_withdrawal_rate": Binding("slider", 0, 0.05, 0.001),
        **{key: common_slider for key in (
            "persona_employment_rate", "persona_has_family_rate", "persona_disability_rate",
            "persona_digital_literacy_mean", "grading_midterm_weight", "grading_final_weight",
            "grading_grade_floor", "grading_pass_threshold", "grading_distinction_threshold",
            "grading_late_penalty",
        )},
        "grading_assessment_mode": Binding("select", choices=("mixed", "exam_only", "continuous")),
        "grading_grading_method": Binding("select", choices=("absolute", "relative")),
        "grading_missing_policy": Binding("select", choices=("zero", "redistribute")),
        **{f"inst_{f.name}": common_slider for f in fields(InstitutionalConfig)},
        **{f"engine_{f.name}": Binding("numeric", step=1 if f.name == "_MISSED_STREAK_CAP" else 0.001)
           for f in fields(EngineConfig)},
    }


SCALAR_BINDINGS = _scalar_bindings()
DISTRIBUTIONS = {
    f"persona_{key}": tuple(getattr(PipelineConfig().persona_config, key))
    for key in DISTRIBUTION_FIELDS
}
BINDINGS = {
    **SCALAR_BINDINGS,
    **{f"hurdle_{key}_enabled": Binding("checkbox") for key in HURDLES},
    **{f"hurdle_{key}_threshold": Binding("numeric", 0, 1, "any") for key in HURDLES},
    **{f"{field}_{key}{suffix}": Binding(kind, 0, 1, 0.01)
       for field, keys in DISTRIBUTIONS.items() for key in keys
       for suffix, kind in (("", "slider"), ("_num", "numeric"))},
}


def widget_values(config: PipelineConfig) -> dict[str, Any]:
    """Expand distributions and component maps into the controls they own."""
    flat = config_to_dict(config)
    values = {key: flat[key] for key in SCALAR_BINDINGS}
    thresholds = config.grading_config.component_pass_thresholds
    for key in HURDLES:
        values[f"hurdle_{key}_enabled"] = key in thresholds
        # Zero only fills a disabled editor. It never enters the component map.
        values[f"hurdle_{key}_threshold"] = thresholds.get(key, 0.0)
    for field, keys in DISTRIBUTIONS.items():
        dist = flat[field]
        if set(dist) != set(keys):
            raise ValueError(f"{field} has categories {sorted(dist)}, expected {sorted(keys)}")
        for key in keys:
            values[f"{field}_{key}"] = values[f"{field}_{key}_num"] = dist[key]
    return values


def readonly_values(config: PipelineConfig) -> dict[str, Any]:
    """Show settings preserved outside the form, including nested fields."""
    hidden = {}
    blocks = {
        "persona_config": "persona_", "grading_config": "grading_",
        "engine_config": "engine_", "institutional_config": "inst_", "enrollment_config": "",
    }
    for name, value in config.to_dict().items():
        if name in blocks:
            for key, item in value.items():
                flat = blocks[name] + key
                if flat not in SCALAR_BINDINGS and flat not in DISTRIBUTIONS and flat != "grading_component_pass_thresholds":
                    hidden[f"{name}.{key}"] = item
        elif name not in SCALAR_BINDINGS:
            hidden[name] = value
    return hidden


def prepare_dashboard_import(payload: dict) -> DashboardImport:
    """Validate a complete dashboard transaction without touching the session."""
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object saved by the dashboard or PipelineConfig")
    for unsupported in ("n_students", "__bridge_fallback"):
        if unsupported in payload:
            raise ValueError(f"Remove {unsupported} and supply a complete PipelineConfig JSON object")
    if payload.get("use_llm", False) is not False:
        raise ValueError("The dashboard requires use_llm=false because it cannot approve paid runs")
    config = dashboard_config_from_dict(payload)
    if config.export_oulad and config.n_semesters != 1:
        raise ValueError("OULAD export supports a single semester only")
    output_dir = config.output_dir
    if output_dir is None:
        raise ValueError("output_dir is required for dashboard runs")
    BINDINGS["output_dir"].validate("output_dir", output_dir)
    validate_output_dir(output_dir)
    return prepare_controls(config)


def prepare_controls(config: PipelineConfig) -> DashboardImport:
    """Build control updates for a validated import or a built-in preset."""
    updates = []
    for key, value in widget_values(config).items():
        binding = BINDINGS[key]
        binding.validate(key, value)
        updates.append(InputUpdate(key, binding.kind, value))
    # Reject nonfinite values even in the settings that have no widget.
    json.dumps(config.to_dict(), allow_nan=False)
    return DashboardImport(config, tuple(updates), tuple(readonly_values(config)))


# ── Presets ──

PRESETS: dict[str, dict[str, Any]] = {
    "default": {},
    "high_risk": {
        "persona_dropout_base_rate": 0.95,
        "persona_financial_stress_mean": HIGH_RISK_STRESS_MEAN,
        "persona_employment_rate": 0.90,
        "inst_support_services_quality": 0.2,
        "inst_instructional_design_quality": 0.3,
    },
    "low_dropout": {
        "persona_dropout_base_rate": 0.30,
        "persona_financial_stress_mean": LOW_DROPOUT_STRESS_MEAN,
        "persona_self_regulation_mean": LOW_DROPOUT_SELF_MEAN,
        "persona_self_regulation_std": LOW_DROPOUT_SELF_STD,
        "inst_support_services_quality": 0.9,
        "inst_instructional_design_quality": 0.8,
        "inst_teaching_presence_baseline": 0.8,
    },
}

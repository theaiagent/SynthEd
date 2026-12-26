"""Frozen PipelineConfig dataclass for SynthEdPipeline configuration.

Groups serializable constructor parameters into a single immutable
config object.  Non-serializable items (``confirm_callback``) and
internal flags (``_calibration_mode``) remain as direct constructor args.

Usage::

    from synthed.pipeline_config import PipelineConfig
    config = PipelineConfig(seed=123, n_semesters=2)
    pipeline = SynthEdPipeline(config=config)
"""
from __future__ import annotations

import dataclasses
import enum
import logging
import types
import warnings
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from typing import Any, Union

from .agents.persona import PersonaConfig
from .data_output.oulad_mappings import OULAD_GENDERS, semester_to_presentation
from .simulation.engine_config import EngineConfig
from .simulation.enrollment import EnrollmentConfig
from .simulation.environment import Course, ODLEnvironment
from .simulation.grading import REMOVED_SETTINGS as _REMOVED_GRADING_SETTINGS
from .simulation.grading import GradingConfig
from .simulation.institutional import InstitutionalConfig
from .simulation.semester import SemesterCarryOverConfig
from .validation import ReferenceStatistics

logger = logging.getLogger(__name__)

_DEFAULT_COST_THRESHOLD_USD: float = 1.0

# Block types for constructor validation and from_dict() reconstruction.
_NESTED_FIELDS: dict[str, type] = {
    "persona_config": PersonaConfig,
    "environment": ODLEnvironment,
    "institutional_config": InstitutionalConfig,
    "grading_config": GradingConfig,
    "engine_config": EngineConfig,
    "reference_stats": ReferenceStatistics,
    "enrollment_config": EnrollmentConfig,
}


def _coerce_field_types(cls: type, raw: dict) -> dict:
    """Coerce serialized values back to their declared field types.

    Handles tuples, enums and the two ODLEnvironment event calendars.
    Course reconstruction is handled by :func:`_reconstruct_nested`.
    """
    import enum as _enum
    import typing

    hints = typing.get_type_hints(cls)
    coerced = dict(raw)
    for name, val in raw.items():
        if cls is ODLEnvironment and name in {"scheduled_events", "positive_events"} and isinstance(val, dict):
            try:
                coerced[name] = _restore_event_weeks(val)
            except ValueError as exc:
                raise ValueError(f"{name}: {exc}") from exc
            continue
        if name not in hints or val is None:
            continue
        hint = hints[name]
        # Unwrap Optional / Union with None (e.g. tuple[float,float] | None)
        args = getattr(hint, "__args__", None)
        origin = getattr(hint, "__origin__", None)
        if origin is Union or isinstance(hint, types.UnionType) or (args and type(None) in args):
            non_none = [a for a in args if a is not type(None)]
            if len(non_none) == 1:
                hint = non_none[0]
                origin = getattr(hint, "__origin__", None)
                args = getattr(hint, "__args__", None)
        # tuple fields: list -> tuple
        if origin is tuple and isinstance(val, list):
            coerced[name] = tuple(val)
        elif hint is tuple and isinstance(val, list):
            coerced[name] = tuple(val)
        # enum fields: int/str -> Enum
        elif isinstance(hint, type) and issubclass(hint, _enum.Enum):
            coerced[name] = hint(val)
    return coerced


def _restore_event_weeks(raw: dict[int | str, str]) -> dict[int, str]:
    """Restore positive integer calendar keys without collisions or coercion loss.

    Canonical decimal strings (``"7"``) and positive integers are accepted.
    Booleans, zero, negative and noncanonical keys are rejected; event text
    and weeks beyond a particular simulation horizon are preserved.
    """
    restored = {}
    for key, event in raw.items():
        if type(key) is int and key > 0:
            week = key
        elif isinstance(key, str) and key.isascii() and key.isdecimal() and not key.startswith("0"):
            week = int(key)
        else:
            raise ValueError(f"Invalid event week key {key!r}; expected a positive integer or canonical decimal string")
        if week in restored:
            raise ValueError(f"Duplicate event week {week} after normalizing key {key!r}")
        restored[week] = event
    return restored


def _without_removed_grading_settings(raw: dict) -> dict:
    """Copy of a saved grading config without the settings that were removed.

    Earlier versions wrote these settings into every saved configuration, and
    none of them changed a simulation result, so dropping them reproduces the
    saved run. Any other unknown key still fails in ``GradingConfig``.
    """
    dropped = sorted(_REMOVED_GRADING_SETTINGS.intersection(raw))
    if not dropped:
        return raw
    logger.warning(
        "grading_config: ignoring %s; these settings were removed from GradingConfig "
        "and had no effect on simulation results",
        ", ".join(dropped),
    )
    return {key: value for key, value in raw.items() if key not in _REMOVED_GRADING_SETTINGS}


def persona_from_settings(raw: Mapping[str, Any]) -> PersonaConfig:
    """Restore v2.0.0 input semantics and missing defaults for unmarked files."""
    if "parameter_semantics" not in raw:
        warnings.warn(
            "Missing persona parameter_semantics. Using legacy v2.0.0 inputs for "
            "self-regulation and financial stress. Set parameter_semantics to "
            "'legacy' to keep these inputs or 'population' for population targets.",
            UserWarning,
            stacklevel=2,
        )
    if raw.get("parameter_semantics", "legacy") == "legacy":
        raw = {
            "parameter_semantics": "legacy",
            "self_regulation_mean": 0.42,
            "self_regulation_std": 0.20,
            "financial_stress_mean": 0.55,
            **raw,
        }
    return PersonaConfig(**_coerce_field_types(PersonaConfig, dict(raw)))


def _reconstruct_nested(cls: type, raw: dict) -> Any:
    """Reconstruct a nested dataclass from a raw dict.

    Handles ODLEnvironment specially because its ``courses`` field
    is ``list[Course]`` which needs element-wise reconstruction.
    Coerces tuples and enums back to their declared types.
    """
    if cls is PersonaConfig:
        return persona_from_settings(raw)
    if cls is GradingConfig:
        raw = _without_removed_grading_settings(raw)
    coerced = _coerce_field_types(cls, raw)
    if cls is ODLEnvironment and coerced.get("courses") is not None:
        courses = [Course(**_coerce_field_types(Course, c)) for c in coerced["courses"]]
        remaining = {k: v for k, v in coerced.items() if k != "courses"}
        return cls(courses=courses, **remaining)
    return cls(**coerced)


def _not_a_block(key: str, block: type, value: Any, *, optional: bool = False) -> str:
    """Message for a nested block that is neither a mapping nor its own class."""
    accepted = f"a mapping or a {block.__name__}" + (", or null" if optional else "")
    return f"{key} must be {accepted}, got {type(value).__name__}"


class EnrollmentTargetingError(ValueError):
    """A saved or submitted target requires a curve for enrollment-aware dropout."""


@dataclass(frozen=True)
class PipelineConfig:
    """Frozen configuration for :class:`SynthEdPipeline`.

    Enrollment modeling is opt-in. Older configurations keep the
    original permanent-withdrawal behavior.

    Use ``dataclasses.replace()`` for overrides::

        new_cfg = replace(config, seed=99, n_semesters=3)
    """

    # Domain configs (nested frozen dataclasses)
    persona_config: PersonaConfig = field(default_factory=PersonaConfig)
    environment: ODLEnvironment = field(default_factory=ODLEnvironment)
    institutional_config: InstitutionalConfig = field(
        default_factory=InstitutionalConfig,
    )
    grading_config: GradingConfig = field(default_factory=GradingConfig)
    engine_config: EngineConfig = field(default_factory=EngineConfig)
    reference_stats: ReferenceStatistics = field(
        default_factory=ReferenceStatistics,
    )

    # Simulation scalars
    seed: int = 42
    n_semesters: int = 1
    carry_over_config: Any | None = None
    target_dropout_range: tuple[float, float] | None = None

    # Output
    output_dir: str | None = "./output"
    export_oulad: bool = False

    # LLM
    llm_model: str = "gpt-4o-mini"
    llm_base_url: str | None = None
    use_llm: bool = False

    # Cost
    cost_threshold: float = _DEFAULT_COST_THRESHOLD_USD

    # Append new settings to preserve positional construction.
    model_enrollment: bool = False
    enrollment_config: EnrollmentConfig = field(default_factory=EnrollmentConfig)

    def __post_init__(self) -> None:
        if not isinstance(self.model_enrollment, bool):
            raise TypeError("model_enrollment must be a boolean")
        if self.model_enrollment and self.target_dropout_range is not None:
            raise EnrollmentTargetingError("Dropout targeting does not yet support model_enrollment")
        for key, block in _NESTED_FIELDS.items():
            value = getattr(self, key)
            if not isinstance(value, block):
                raise TypeError(f"{key} must be an instance of {block.__name__}, got {type(value).__name__}")
        if not isinstance(self.carry_over_config, SemesterCarryOverConfig | None):
            raise TypeError(
                "carry_over_config must be an instance of SemesterCarryOverConfig or None, "
                f"got {type(self.carry_over_config).__name__}"
            )
        if self.seed < 0:
            raise ValueError(f"seed must be >= 0, got {self.seed}")
        if self.n_semesters < 1:
            raise ValueError(
                f"n_semesters must be >= 1, got {self.n_semesters}",
            )
        if self.cost_threshold < 0:
            raise ValueError(
                f"cost_threshold must be >= 0, got {self.cost_threshold}",
            )
        if self.target_dropout_range is not None:
            if len(self.target_dropout_range) != 2:
                raise ValueError(
                    "target_dropout_range must be a 2-tuple: (lo, hi)",
                )
            lo, hi = self.target_dropout_range
            if not (0.0 <= lo <= 1.0 and 0.0 <= hi <= 1.0):
                raise ValueError(
                    f"target_dropout_range values must be within [0, 1], got {self.target_dropout_range}",
                )
            if lo > hi:
                raise ValueError(
                    f"target_dropout_range must have lo <= hi, got {self.target_dropout_range}",
                )
            # The rule of CalibrationMap.estimate_from_range, which reads the range
            if not 0.0 < lo < hi < 1.0:
                raise ValueError(
                    f"target_dropout_range must satisfy 0 < lower < upper < 1, got {self.target_dropout_range}",
                )
        if self.export_oulad:
            if self.output_dir is None:
                raise ValueError(
                    "export_oulad needs an output directory; set output_dir or turn off export_oulad"
                )
            semester_to_presentation(self.environment.semester_name)
            shares = self.persona_config.gender_distribution
            unmapped = [label for label, share in shares.items() if share > 0 and label not in OULAD_GENDERS]
            if unmapped:
                raise ValueError(
                    f"gender_distribution has labels {unmapped} that the OULAD format cannot "
                    f"hold; use {sorted(OULAD_GENDERS)} or turn off export_oulad"
                )

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dict.

        Nested dataclasses are converted recursively with enum support.
        """

        def _serialize(obj: Any) -> Any:
            if obj is None:
                return None
            if isinstance(obj, enum.Enum):
                return obj.value
            if isinstance(obj, EnrollmentConfig):
                return obj.to_dict()
            if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
                return {
                    k: _serialize(v)
                    for k, v in dataclasses.asdict(obj).items()
                }
            if isinstance(obj, dict):
                return {k: _serialize(v) for k, v in obj.items()}
            if isinstance(obj, (list, tuple)):
                return [_serialize(v) for v in obj]
            return obj

        result: dict[str, Any] = {}
        for f in fields(self):
            result[f.name] = _serialize(getattr(self, f.name))
        # Keep the legacy wire format unless there is a setting to preserve.
        if not self.model_enrollment and self.enrollment_config == EnrollmentConfig():
            del result["model_enrollment"], result["enrollment_config"]
        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PipelineConfig:
        """Reconstruct from a dict produced by :meth:`to_dict`.

        Nested dataclass fields are reconstructed using the
        ``_NESTED_FIELDS`` registry. Environment calendar keys and custom
        semester carry-over settings are restored without modifying ``data``.

        Raises:
            TypeError: If a nested block is neither a mapping nor an object of
                its class, or ``carry_over_config`` is none of mapping,
                ``SemesterCarryOverConfig`` and ``None``. The message names the key.
        """
        kwargs: dict[str, Any] = {}
        for key, val in data.items():
            if key in _NESTED_FIELDS:
                block = _NESTED_FIELDS[key]
                if isinstance(val, Mapping):
                    kwargs[key] = _reconstruct_nested(block, dict(val))
                elif isinstance(val, block):
                    kwargs[key] = val
                else:
                    raise TypeError(_not_a_block(key, block, val))
            elif key == "target_dropout_range" and isinstance(val, list):
                kwargs[key] = tuple(val)
            elif key == "carry_over_config":
                if isinstance(val, Mapping):
                    kwargs[key] = SemesterCarryOverConfig(**val)
                elif val is None or isinstance(val, SemesterCarryOverConfig):
                    kwargs[key] = val
                else:
                    raise TypeError(_not_a_block(key, SemesterCarryOverConfig, val, optional=True))
            else:
                kwargs[key] = val
        if "persona_config" not in kwargs:
            kwargs["persona_config"] = persona_from_settings({})
        return cls(**kwargs)

"""
Trait-based calibrator using Bayesian optimization (Optuna).

Optimizes SynthEd simulation parameters to minimize the distance between
synthetic output distributions and real OULAD reference data. Uses the
parameter space and override mechanism from the Sobol sensitivity module.

Phase 2 of the trait-based calibration pipeline:
  Phase 1 (Sobol) → identifies which parameters matter most
  Phase 2 (this) → optimizes those parameters against OULAD targets
  Phase 3 (validation) → compares three scalar metrics with selected OULAD modules
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass

import optuna

from .. import __version__
from ..agents.persona import PersonaConfig
from .oulad_targets import OuladTargets
from ._seeds import checked_seeds
from .sobol_sensitivity import SobolParameter, SOBOL_PARAMETER_SPACE, resolve_parameters
from ._sim_runner import UndefinedMetricError, require_metrics, run_simulation_with_overrides

logger = logging.getLogger(__name__)

# Suppress Optuna's verbose trial logging (we log our own progress)
optuna.logging.set_verbosity(optuna.logging.WARNING)


# ─────────────────────────────────────────────
# Loss functions
# ─────────────────────────────────────────────

def squared_error(predicted: float, target: float) -> float:
    """Squared difference between predicted and target."""
    return (predicted - target) ** 2


def normalized_squared_error(predicted: float, target: float) -> float:
    """Squared error normalized by target magnitude to balance scales."""
    if target == 0.0:
        return predicted ** 2
    return ((predicted - target) / target) ** 2


# ─────────────────────────────────────────────
# Results
# ─────────────────────────────────────────────

@dataclass(frozen=True)
class CalibrationResult:
    """Result of a trait-based calibration run."""
    best_params: dict[str, float]       # optimized parameter values
    best_loss: float                    # final composite loss
    dropout_loss: float                 # dropout rate component
    gpa_loss: float                     # GPA mean component
    engagement_loss: float              # engagement component
    n_trials: int                       # total Optuna trials
    target_dropout: float               # OULAD target
    achieved_dropout: float             # best trial's dropout
    target_gpa: float                   # OULAD target
    achieved_gpa: float                 # best trial's GPA
    parameter_names: tuple[str, ...]    # names in order
    n_failed_trials: int = 0            # trials without a defined mean, not optimized on
    calibration_seeds: tuple[int, ...] | None = None
    calibration_modules: tuple[str, ...] | None = None


# ─────────────────────────────────────────────
# Calibrator
# ─────────────────────────────────────────────

_DROPOUT_WEIGHT: float = 0.40    # dropout rate match priority
_GPA_WEIGHT: float = 0.40       # GPA distribution match
_ENGAGEMENT_WEIGHT: float = 0.20  # engagement level match
_STUDY_SETTINGS = "synthed.trait_calibrator.settings"

# What _objective records on every completed trial and run() reports
_TRIAL_RESULTS: tuple[str, ...] = (
    "dropout_loss", "gpa_loss", "engagement_loss", "achieved_dropout", "achieved_gpa",
)


def _is_finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _name_list(names: list[str], limit: int = 5, width: int = 60) -> str:
    """Names of a study that this package did not write, quoted and bounded."""
    shown = ", ".join(repr(name[:width]) for name in names[:limit])
    return shown + (f" and {len(names) - limit} more" if len(names) > limit else "")


class TraitCalibrator:
    """
    Bayesian optimization of SynthEd parameters against OULAD targets.

    Uses Optuna's Tree-structured Parzen Estimator (TPE) to search the
    parameter space defined by SobolParameter entries. Each trial runs
    a full SynthEd simulation and computes a weighted loss against
    real OULAD statistics.

    Usage:
        targets = extract_targets("oulad/")
        calibrator = TraitCalibrator(targets, n_students=200)
        result = calibrator.run(n_trials=100)
        print(result.best_params)
    """

    def __init__(
        self,
        targets: OuladTargets,
        n_students: int = 200,
        seed: int = 42,
        parameters: tuple[SobolParameter, ...] | None = None,
        dropout_weight: float = _DROPOUT_WEIGHT,
        gpa_weight: float = _GPA_WEIGHT,
        engagement_weight: float = _ENGAGEMENT_WEIGHT,
    ):
        self.targets = targets
        self.n_students = n_students
        self.seed = seed
        self.parameters = resolve_parameters(parameters)
        self.dropout_weight = dropout_weight
        self.gpa_weight = gpa_weight
        self.engagement_weight = engagement_weight
        self._default_config = PersonaConfig()

    @property
    def seed(self) -> int:
        return self._seed

    @seed.setter
    def seed(self, value: int) -> None:
        self._seed, = checked_seeds((value,), "seed")

    def run(
        self,
        n_trials: int = 100,
        timeout: float | None = None,
        study: optuna.Study | None = None,
    ) -> CalibrationResult:
        """
        Run Bayesian optimization.

        Args:
            n_trials: Maximum number of optimization trials.
            timeout: Optional timeout in seconds.
            study: A fresh study or a study of an earlier ``run()`` with the
                same targets, weights, search space, seed, cohort size and
                SynthEd version.

        Returns:
            CalibrationResult with optimized parameters and metrics.

        Raises:
            ValueError: If prior settings are missing or differ, the study
                does not minimize a single value, or a completed trial has
                incompatible parameters, distributions or recorded results.
                These checks precede optimization, even with zero new trials.
        """
        if study is None:
            study = optuna.create_study(
                direction="minimize",
                sampler=optuna.samplers.TPESampler(seed=self.seed),
            )
        self._prepare_study(study)

        logger.info(
            "Starting trait calibration: %d params, %d trials, %d students/trial",
            len(self.parameters), n_trials, self.n_students,
        )

        # A trial whose simulation has no retained student or no graded item has
        # no loss. It is recorded as failed and takes no part in the search.
        # Only the trials of this call: a resumed study can hold older ones,
        # and a trial queued in it earlier is evaluated in place.
        new_trials: list[optuna.trial.FrozenTrial] = []
        study.optimize(
            self._objective,
            n_trials=n_trials,
            timeout=timeout,
            catch=(UndefinedMetricError,),
            callbacks=[lambda _study, trial: new_trials.append(trial)],
        )

        failed = sum(t.state == optuna.trial.TrialState.FAIL for t in new_trials)
        if failed:
            logger.warning(
                "%d of %d trials had an undefined mean and were recorded as failed",
                failed, len(new_trials),
            )
        if not any(t.state == optuna.trial.TrialState.COMPLETE for t in study.trials):
            if not new_trials:
                raise ValueError("trait calibration ran no trial; n_trials must be at least 1")
            raise UndefinedMetricError(
                f"trait calibration has no completed trial: {failed} of "
                f"{len(new_trials)} trials had an undefined mean. Use more "
                f"students per trial or narrower bounds."
            )
        best = study.best_trial
        logger.info(
            "Calibration complete: loss=%.4f after %d trials",
            best.value, len(study.trials),
        )

        # Every completed trial was written by this objective: the supplied
        # study was checked above and the new trials come from _objective.
        return CalibrationResult(
            best_params=dict(best.params),
            best_loss=best.value,
            dropout_loss=best.user_attrs["dropout_loss"],
            gpa_loss=best.user_attrs["gpa_loss"],
            engagement_loss=best.user_attrs["engagement_loss"],
            n_trials=len(study.trials),
            target_dropout=self.targets.overall_dropout_rate,
            achieved_dropout=best.user_attrs["achieved_dropout"],
            target_gpa=self.targets.gpa_mean,
            achieved_gpa=best.user_attrs["achieved_gpa"],
            parameter_names=tuple(p.name for p in self.parameters),
            n_failed_trials=failed,
            calibration_seeds=(self.seed,),
            calibration_modules=tuple(sorted(self.targets.module_dropout_rates)) or None,
        )

    def _study_settings(self) -> dict[str, float | bool | str | list[str] | None]:
        """Store the inputs, target provenance, search space and version as JSON."""
        settings: dict[str, float | bool | str | list[str] | None] = {
            "calibration_modules": sorted(self.targets.module_dropout_rates) or None,
            "overall_dropout_rate": self.targets.overall_dropout_rate,
            "gpa_mean": self.targets.gpa_mean,
            "engagement_cv": self.targets.engagement_cv,
            "dropout_weight": self.dropout_weight,
            "gpa_weight": self.gpa_weight,
            "engagement_weight": self.engagement_weight,
            "n_students": self.n_students,
            "seed": self.seed,
            # A model change can give the same parameters another loss.
            "synthed_version": __version__,
        }
        for p in self.parameters:
            settings[f"{p.name}.lower"] = p.lower
            settings[f"{p.name}.upper"] = p.upper
            settings[f"{p.name}.log_scale"] = p.log_scale
            settings[f"{p.name}.step"] = p.step
        return settings

    def _prepare_study(self, study: optuna.Study) -> None:
        """Bind a fresh study to this objective or check the settings and prior trials.

        Combining trials with different targets or weights would rank losses
        that measure different things. Check individual completed trials too,
        since Optuna lets callers add trials from other objectives.
        """
        directions = [direction.name.lower() for direction in study.directions]
        if directions != ["minimize"]:
            raise ValueError(
                "study must minimize a single loss, as this calibrator does; its "
                f"directions are {directions}"
            )
        attrs = study.user_attrs
        settings = self._study_settings()
        if _STUDY_SETTINGS in attrs:
            recorded = attrs[_STUDY_SETTINGS]
            if not isinstance(recorded, dict) or not all(isinstance(k, str) for k in recorded):
                raise ValueError("study has invalid TraitCalibrator settings")
            changed = sorted(
                name for name in settings.keys() | recorded.keys()
                if name not in settings or name not in recorded or settings[name] != recorded[name]
            )
            if changed:
                raise ValueError(
                    f"study settings differ for {_name_list(changed)}. "
                    "Resume with the original settings or start a new study."
                )

        expected = {p.name for p in self.parameters}
        log_scale = {p.name: p.log_scale for p in self.parameters}
        trials = study.trials
        for trial in trials:
            if trial.state != optuna.trial.TrialState.COMPLETE:
                continue
            problems = []
            missing = sorted(expected - set(trial.params))
            if missing:
                problems.append("lacks the parameters " + ", ".join(missing))
            foreign = sorted(set(trial.params) - expected)
            if foreign:
                problems.append("has the parameters " + _name_list(foreign) + " of another search")
            # The objective draws every parameter from a float distribution.
            # Optuna fails a new trial on another kind or another log setting
            # once its sampler reads the older trials.
            other_kind = sorted(
                name for name in expected & set(trial.params)
                if not isinstance(
                    trial.distributions.get(name), optuna.distributions.FloatDistribution,
                )
                or trial.distributions[name].log != log_scale[name]
            )
            if other_kind:
                problems.append(
                    "draws the parameters " + ", ".join(other_kind)
                    + " from another kind of distribution"
                )
            unmeasured = [
                name for name in _TRIAL_RESULTS if not _is_finite_number(trial.user_attrs.get(name))
            ]
            if unmeasured:
                problems.append("has no finite number for the results " + ", ".join(unmeasured))
            # A completed trial can be copied into a different study.
            if trial.user_attrs.get("calibration_seed") != self.seed:
                problems.append("has a missing or different calibration seed")
            if ("calibration_modules" not in trial.user_attrs
                    or trial.user_attrs["calibration_modules"] != settings["calibration_modules"]):
                problems.append("has missing or different calibration modules")
            if problems:
                raise ValueError(
                    f"study trial {trial.number} was not written by this calibrator: it "
                    + "; ".join(problems)
                    + ". Resume only a study from an earlier run() with the same parameters."
                )

        if _STUDY_SETTINGS not in attrs:
            # Queued trials have yet to run and cannot carry an earlier loss.
            if any(t.state != optuna.trial.TrialState.WAITING for t in trials):
                raise ValueError(
                    "study has prior trials but no recorded TraitCalibrator settings. "
                    "Start a new study."
                )
            study.set_user_attr(_STUDY_SETTINGS, settings)

    def _objective(self, trial: optuna.Trial) -> float:
        """Optuna objective: weighted composite loss vs OULAD targets.

        Raises:
            UndefinedMetricError: If the simulation has no mean GPA or no mean
                engagement. ``run()`` records such a trial as failed.
        """
        overrides: dict[str, float] = {}
        for p in self.parameters:
            if p.log_scale:
                value = trial.suggest_float(p.name, p.lower, p.upper, log=True)
            elif p.step is not None:
                value = trial.suggest_float(p.name, p.lower, p.upper, step=p.step)
            else:
                value = trial.suggest_float(p.name, p.lower, p.upper)
            overrides[p.name] = value

        metrics = run_simulation_with_overrides(
            overrides, self.n_students, self.seed, self._default_config,
        )

        mean_gpa, mean_eng, std_eng = require_metrics(
            metrics, ("mean_gpa", "mean_engagement", "std_engagement"),
            f"trait calibration trial {trial.number}",
        )
        dropout_loss = normalized_squared_error(
            metrics["dropout_rate"], self.targets.overall_dropout_rate,
        )
        gpa_loss = normalized_squared_error(mean_gpa, self.targets.gpa_mean)

        # Engagement: compare CV (coefficient of variation) — scale-independent.
        # SynthEd engagement is 0-1 probability, OULAD is clicks/day.
        # Absolute values are incomparable; CV captures distribution shape.
        synthed_cv = std_eng / mean_eng if mean_eng > 0 else 0.0
        engagement_loss = normalized_squared_error(
            synthed_cv, self.targets.engagement_cv,
        )

        composite = (
            self.dropout_weight * dropout_loss
            + self.gpa_weight * gpa_loss
            + self.engagement_weight * engagement_loss
        )

        trial.set_user_attr("calibration_seed", self.seed)
        trial.set_user_attr("calibration_modules", sorted(self.targets.module_dropout_rates) or None)
        trial.set_user_attr("dropout_loss", round(dropout_loss, 6))
        trial.set_user_attr("gpa_loss", round(gpa_loss, 6))
        trial.set_user_attr("engagement_loss", round(engagement_loss, 6))
        trial.set_user_attr("achieved_dropout", round(metrics["dropout_rate"], 4))
        trial.set_user_attr("achieved_gpa", round(mean_gpa, 3))

        if trial.number % 10 == 0:
            logger.info(
                "  Trial %d: loss=%.4f (dropout=%.3f, gpa=%.3f)",
                trial.number, composite,
                metrics["dropout_rate"], mean_gpa,
            )

        return composite


def select_top_parameters(
    rankings: list,
    top_n: int = 15,
) -> tuple[SobolParameter, ...]:
    """
    Select top-N parameters from Sobol rankings for calibration.

    Filters SOBOL_PARAMETER_SPACE to only include the most influential
    parameters as determined by Phase 1 Sobol analysis.

    Args:
        rankings: List of SobolRanking from SobolAnalyzer.rank().
        top_n: Number of top parameters to select.

    Returns:
        Tuple of SobolParameter for the top-N most important parameters.
    """
    top_names = {r.parameter for r in rankings[:top_n]}
    return tuple(p for p in SOBOL_PARAMETER_SPACE if p.name in top_names)

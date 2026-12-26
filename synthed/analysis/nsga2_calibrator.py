"""Multi-objective calibration using Optuna NSGAIISampler (NSGA-II)."""
from __future__ import annotations

import logging
import warnings
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, fields
from functools import partial

import numpy as np
import optuna
from optuna.samplers import NSGAIISampler

from ._calibration_seeds import require_disjoint, seed_union, stage_seeds, validate_optimizer_seed
from ._seeds import checked_seeds
from ._sim_runner import UndefinedMetricError, require_metrics, run_simulation_with_overrides
from .pareto_utils import (
    ParetoSolution, ParetoResult, find_knee_point, compute_hypervolume, pareto_front_and_knee,
)
from .sobol_sensitivity import (
    SobolAnalyzer,
    SobolParameter,
    SobolRanking,
    SOBOL_PARAMETER_SPACE,
)

from ..benchmarks.profiles import BenchmarkProfile

logger = logging.getLogger(__name__)

# Lowest mean final engagement of retained students that a solution may have.
# Assumption: the value has no empirical source. It keeps the search away from
# parameter sets under which the students who stay hardly take part.
_MIN_ENGAGEMENT: float = 0.1
_WORKER_TIMEOUT_S: int = 300
# Means a trial needs: GPA for its objective, engagement for its constraint.
_TRIAL_MEANS: tuple[str, ...] = ("mean_gpa", "mean_engagement")


class NSGAIICalibrationError(RuntimeError):
    """Raised when NSGA-II has no parameter to vary, finds no feasible solution or gets an unknown profile."""


def select_nsga2_parameters(
    rankings: list[SobolRanking],
    top_n: int = 20,
    exclude_prefixes: tuple[str, ...] = ("config.", "inst."),
    force_include: frozenset[str] = frozenset(),
) -> tuple[SobolParameter, ...]:
    """Select top-N Sobol params, excluding config/inst (fixed per profile).

    Parameters forced via *force_include* are always present and count
    towards *top_n*; remaining slots are filled from the Sobol ranking.

    Names are looked up in ``SOBOL_PARAMETER_SPACE``: a ranked name outside it is
    dropped without a message, and the returned bounds are the built-in ones, not
    the bounds that were screened.
    """
    # Validate force_include
    if force_include:
        sobol_names = {p.name for p in SOBOL_PARAMETER_SPACE}
        unknown = force_include - sobol_names
        if unknown:
            raise ValueError(f"Unknown force_include parameters: {sorted(unknown)}")
        forbidden = [
            name for name in force_include
            if any(name.startswith(prefix) for prefix in exclude_prefixes)
        ]
        if forbidden:
            raise ValueError(
                f"force_include cannot contain fixed-prefix parameters: {sorted(forbidden)}"
            )

    # Collect force-included params
    forced = tuple(
        p for p in SOBOL_PARAMETER_SPACE
        if p.name in force_include
    )
    forced_names = {p.name for p in forced}

    # Then fill remaining slots from Sobol ranking
    filtered = [
        r for r in rankings
        if not any(r.parameter.startswith(prefix) for prefix in exclude_prefixes)
        and r.parameter not in forced_names
    ]
    remaining_slots = top_n - len(forced)
    selected_names = {r.parameter for r in filtered[:max(0, remaining_slots)]}

    ranked = tuple(
        p for p in SOBOL_PARAMETER_SPACE
        if p.name in selected_names
    )
    return forced + ranked


@dataclass(frozen=True)
class _Holdout:
    """Account for every candidate that can affect a selection."""

    training: tuple[int, ...]
    reevaluation: tuple[int, ...]
    benchmark: tuple[int, ...]
    incomplete: bool
    seeds: tuple[int, ...]


def _holdout(
    solutions: tuple[ParetoSolution, ...], profile: BenchmarkProfile,
    benchmark_seeds: tuple[int, ...] | None, requested: tuple[int, ...] | None, name: str,
) -> _Holdout:
    def recorded(field: str) -> tuple[int, ...]:
        return seed_union(*(
            checked_seeds(values, field)
            for sol in solutions if (values := getattr(sol, field))
        ))

    training = recorded("training_seeds")
    reevaluation = recorded("reevaluation_seeds")
    benchmark = recorded("benchmark_seeds")
    if benchmark_seeds is not None:
        benchmark = seed_union(benchmark, checked_seeds(benchmark_seeds, "benchmark_seeds"))
    if not benchmark:
        benchmark = checked_seeds((profile.seed,), "benchmark_seeds")
    require_disjoint(training, reevaluation, "training_seeds", "reevaluation_seeds")
    require_disjoint(training + reevaluation, benchmark, "calibration_seeds", "benchmark_seeds")
    incomplete = any(sol.calibration_seeds is None for sol in solutions)
    excluded = training + reevaluation + benchmark
    # As for plain OULAD parameters, avoid 42 by default when training is
    # unknown. An explicit 42 is an error only if it was actually reserved.
    if incomplete and requested is None:
        excluded += (42,)
    seeds = stage_seeds(requested, name, excluded=excluded, size=3)
    if incomplete:
        warnings.warn(
            f"Incomplete training history. Independence of {name}={seeds} is unverified.",
            UserWarning, stacklevel=3,
        )
    return _Holdout(training, reevaluation, benchmark, incomplete, seeds)


class NSGAIICalibrator:
    """Multi-objective calibrator using Optuna NSGAIISampler.

    Fixes config.* and inst.* parameters to profile values and optimizes
    only engine/theory/grading constants. Two objectives (dropout_error,
    gpa_error) with three hard constraints (engagement floor, dropout range).

    When ``n_workers > 1``, simulations run in separate processes via
    ``ProcessPoolExecutor`` to bypass the GIL. Uses Optuna's ask/tell API
    with batch size = ``pop_size`` (one NSGA-II generation per batch) to
    preserve generational selection semantics.

    Windows note: Entry-point scripts calling this class with ``n_workers > 1``
    must be protected with ``if __name__ == "__main__":``.
    """

    def __init__(
        self,
        n_students: int = 500,
        seed: int = 42,
        n_workers: int = 1,
    ) -> None:
        self._n_students = n_students
        self._seed = validate_optimizer_seed(seed)
        self._n_workers = n_workers

    def run(
        self,
        profile: str | BenchmarkProfile,
        pop_size: int = 80,
        n_trials: int = 8000,
        sobol_rankings: list[SobolRanking] | None = None,
        sobol_top_n: int = 20,
        force_include: frozenset[str] = frozenset(),
        *,
        sobol_seeds: tuple[int, ...] | None = None,
        training_seeds: tuple[int, ...] | None = None,
        benchmark_seeds: tuple[int, ...] | None = None,
    ) -> ParetoResult:
        """Use precomputed rankings or screen with separately configured simulator seeds.

        For precomputed rankings, supply the union of the screen and all
        optimizer seeds as training_seeds to verify later holdouts. Otherwise
        only this optimizer's seed is known. Reserve the profile seed unless
        an explicit benchmark list replaces it.
        """
        from ..benchmarks.profiles import PROFILES

        if isinstance(profile, str):
            if profile not in PROFILES:
                raise NSGAIICalibrationError(
                    f"Unknown profile '{profile}'. "
                    f"Available: {list(PROFILES)}"
                )
            resolved = PROFILES[profile]
            profile_name = profile
        else:
            resolved = profile
            profile_name = resolved.name

        # Parameter selection
        if sobol_rankings is not None and sobol_seeds is not None:
            raise ValueError("Provide either sobol_rankings or sobol_seeds")
        benchmark = checked_seeds(
            (resolved.seed,) if benchmark_seeds is None else benchmark_seeds, "benchmark_seeds",
        )
        incomplete = sobol_rankings is not None and training_seeds is None
        if sobol_rankings is None:
            if training_seeds is not None:
                raise ValueError("training_seeds requires precomputed sobol_rankings")
            logger.info("Running Sobol analysis for parameter selection...")
            analyzer = SobolAnalyzer(
                n_students=self._n_students, seeds=sobol_seeds, n_workers=self._n_workers,
            )
            training = seed_union(analyzer.seeds, (self._seed,))
            require_disjoint(training, benchmark, "training_seeds", "benchmark_seeds")
            sobol_results = analyzer.run()
            dropout_result = next(
                r for r in sobol_results if r.metric == "dropout_rate"
            )
            sobol_rankings = analyzer.rank(dropout_result)
        else:
            training = (self._seed,) if training_seeds is None else checked_seeds(training_seeds, "training_seeds")
            if self._seed not in training:
                raise ValueError(f"training_seeds must include optimizer seed {self._seed}")
            require_disjoint(training, benchmark, "training_seeds", "benchmark_seeds")

        params = select_nsga2_parameters(sobol_rankings, top_n=sobol_top_n, force_include=force_include)
        if not params:
            raise NSGAIICalibrationError(
                "The selection contains no parameter of SOBOL_PARAMETER_SPACE; "
                "check sobol_rankings, sobol_top_n and force_include"
            )
        param_names = tuple(p.name for p in params)
        zero_intervals = tuple(
            row.parameter for row in sobol_rankings
            if row.parameter in param_names and row.interval_includes_zero
        )
        if zero_intervals:
            logger.info("Selected parameters with conditional ST intervals including zero: %s", zero_intervals)
        logger.info(
            "Selected %d parameters for NSGA-II: %s",
            len(params), ", ".join(param_names),
        )

        # Targets and fixed overrides
        target_dropout = resolved.reference_stats.dropout_rate
        target_gpa = resolved.reference_stats.gpa_mean
        fixed_overrides = self._build_fixed_overrides(resolved)
        lo, hi = resolved.expected_dropout_range

        # Constraints
        def constraints_func(
            trial: optuna.trial.FrozenTrial,
        ) -> list[float]:
            eng = trial.user_attrs["achieved_engagement"]
            drop = trial.user_attrs["achieved_dropout"]
            return [
                _MIN_ENGAGEMENT - eng,  # mean engagement of retained students >= floor
                lo - drop,    # dropout >= lo
                drop - hi,    # dropout <= hi
            ]

        # Study
        optuna.logging.set_verbosity(optuna.logging.WARNING)
        sampler = NSGAIISampler(
            seed=self._seed,
            population_size=pop_size,
            constraints_func=constraints_func,
        )
        study = optuna.create_study(
            directions=["minimize", "minimize"],
            sampler=sampler,
        )
        logger.info(
            "Starting NSGA-II: %d trials, pop_size=%d, %d params, %d workers",
            n_trials, pop_size, len(params), self._n_workers,
        )

        if self._n_workers > 1:
            hv_history = self._run_parallel(
                study, params, fixed_overrides, resolved,
                target_dropout, target_gpa, n_trials, pop_size,
            )
        else:
            hv_history = self._run_sequential(
                study, params, fixed_overrides, resolved,
                target_dropout, target_gpa, n_trials, pop_size,
            )

        # Extract Pareto front
        best_trials = study.best_trials
        n_failed = sum(t.state == optuna.trial.TrialState.FAIL for t in study.trials)
        if n_failed:
            logger.warning(
                "%d of %d trials failed and took no part in the search",
                n_failed, len(study.trials),
            )
        if not best_trials:
            raise NSGAIICalibrationError(
                f"NSGA-II found no feasible solutions for '{profile_name}' "
                f"after {n_trials} evaluations ({n_failed} of them failed, for "
                f"example with an undefined mean). Consider relaxing constraints "
                f"or widening parameter bounds."
            )

        pareto_solutions = tuple(
            ParetoSolution(
                params={p.name: t.params[p.name] for p in params},
                dropout_error=t.values[0],
                gpa_error=t.values[1],
                achieved_dropout=t.user_attrs["achieved_dropout"],
                achieved_gpa=t.user_attrs["achieved_gpa"],
                achieved_engagement=t.user_attrs["achieved_engagement"],
                training_seeds=training,
                benchmark_seeds=benchmark,
                training_seeds_incomplete=incomplete,
            )
            for t in best_trials
        )

        knee = find_knee_point(pareto_solutions)
        logger.info(
            "NSGA-II complete: %d Pareto solutions, knee-point "
            "dropout_err=%.4f gpa_err=%.4f",
            len(pareto_solutions),
            knee.dropout_error,
            knee.gpa_error,
        )

        return ParetoResult(
            profile_name=profile_name,
            pareto_front=pareto_solutions,
            knee_point=knee,
            n_evaluations=len(study.trials),
            parameter_names=param_names,
            hv_history=tuple(hv_history),
            sobol_zero_interval_parameters=zero_intervals,
        )

    def _run_parallel(
        self,
        study: optuna.Study,
        params: tuple[SobolParameter, ...],
        fixed_overrides: dict[str, float],
        profile: BenchmarkProfile,
        target_dropout: float,
        target_gpa: float,
        n_trials: int,
        pop_size: int,
    ) -> list[float]:
        """Run trials with ProcessPoolExecutor for GIL bypass.

        Uses Optuna's ask/tell API: ask for a batch of trials, build
        override dicts in the main process, submit the top-level
        ``run_simulation_with_overrides`` to the pool (picklable),
        then tell results back to Optuna.

        Pool is created once and reused across all generations to avoid
        repeated process spawn overhead on Windows.

        Returns per-generation hypervolume history.
        """
        ref_point = np.array([0.25, 2.0])
        hv_history: list[float] = []
        worker = partial(
            run_simulation_with_overrides,
            n_students=self._n_students,
            seed=self._seed,
            default_config=profile.persona_config,
            calibration_mode=True,
        )
        completed = 0
        pool = ProcessPoolExecutor(max_workers=self._n_workers)
        try:
            while completed < n_trials:
                batch_size = min(pop_size, n_trials - completed)
                trials = [study.ask() for _ in range(batch_size)]

                # Build override dicts in main process (no closures to pickle)
                override_dicts = []
                for trial in trials:
                    overrides = dict(fixed_overrides)
                    for p in params:
                        overrides[p.name] = trial.suggest_float(
                            p.name, p.lower, p.upper, log=p.log_scale,
                        )
                    override_dicts.append(overrides)

                # Submit top-level function to pool (pickle-safe)
                future_to_trial = {
                    pool.submit(worker, overrides=od): trial
                    for od, trial in zip(override_dicts, trials)
                }

                # Collect with as_completed for max throughput
                results_map: dict[int, dict] = {}
                for future in as_completed(future_to_trial, timeout=_WORKER_TIMEOUT_S * batch_size):
                    trial = future_to_trial[future]
                    try:
                        results_map[trial.number] = future.result(timeout=_WORKER_TIMEOUT_S)
                    except Exception as e:
                        logger.warning("Trial %d failed: %s", trial.number, e)

                # Tell Optuna once per trial in order, including worker failures.
                for trial in trials:
                    if trial.number not in results_map:
                        study.tell(trial, state=optuna.trial.TrialState.FAIL)
                        continue
                    result = results_map[trial.number]
                    try:
                        require_metrics(result, _TRIAL_MEANS, f"NSGA-II trial {trial.number}")
                    except UndefinedMetricError as e:
                        # No objective or constraint value exists for this trial.
                        logger.warning("Trial %d failed: %s", trial.number, e)
                        study.tell(trial, state=optuna.trial.TrialState.FAIL)
                        continue
                    trial.set_user_attr("achieved_dropout", result["dropout_rate"])
                    trial.set_user_attr("achieved_gpa", result["mean_gpa"])
                    trial.set_user_attr("achieved_engagement", result["mean_engagement"])
                    trial.set_user_attr("course_pass_rate", result["course_pass_rate"])
                    trial.set_user_attr("course_distinction_rate", result["course_distinction_rate"])

                    dropout_error = abs(result["dropout_rate"] - target_dropout)
                    gpa_error = abs(result["mean_gpa"] - target_gpa)
                    study.tell(trial, (dropout_error, gpa_error))

                # HV tracking per generation
                best = study.best_trials
                if best:
                    pts = np.array([(t.values[0], t.values[1]) for t in best])
                    hv = compute_hypervolume(pts, ref_point)
                    hv_history.append(hv)

                completed += batch_size
                if completed % (pop_size * 5) == 0:
                    logger.info("Progress: %d/%d trials", completed, n_trials)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        return hv_history

    def _run_sequential(
        self,
        study: optuna.Study,
        params: tuple[SobolParameter, ...],
        fixed_overrides: dict[str, float],
        profile: BenchmarkProfile,
        target_dropout: float,
        target_gpa: float,
        n_trials: int,
        pop_size: int,
    ) -> list[float]:
        """Run trials sequentially with ask/tell API and HV tracking."""
        ref_point = np.array([0.25, 2.0])
        hv_history: list[float] = []
        completed = 0

        while completed < n_trials:
            batch_size = min(pop_size, n_trials - completed)

            for _ in range(batch_size):
                trial = study.ask()
                overrides = dict(fixed_overrides)
                for p in params:
                    overrides[p.name] = trial.suggest_float(
                        p.name, p.lower, p.upper, log=p.log_scale,
                    )
                try:
                    result = run_simulation_with_overrides(
                        overrides=overrides,
                        n_students=self._n_students,
                        seed=self._seed,
                        default_config=profile.persona_config,
                        calibration_mode=True,
                    )
                    # Raises for a trial without a mean; recorded as failed below.
                    require_metrics(result, _TRIAL_MEANS, f"NSGA-II trial {trial.number}")
                    trial.set_user_attr("achieved_dropout", result["dropout_rate"])
                    trial.set_user_attr("achieved_gpa", result["mean_gpa"])
                    trial.set_user_attr("achieved_engagement", result["mean_engagement"])
                    trial.set_user_attr("course_pass_rate", result["course_pass_rate"])
                    trial.set_user_attr("course_distinction_rate", result["course_distinction_rate"])

                    dropout_error = abs(result["dropout_rate"] - target_dropout)
                    gpa_error = abs(result["mean_gpa"] - target_gpa)
                    study.tell(trial, (dropout_error, gpa_error))
                except Exception as e:
                    logger.warning("Trial %d failed: %s", trial.number, e)
                    study.tell(trial, state=optuna.trial.TrialState.FAIL)

            completed += batch_size

            best = study.best_trials
            if best:
                pts = np.array([(t.values[0], t.values[1]) for t in best])
                hv = compute_hypervolume(pts, ref_point)
                hv_history.append(hv)

            if completed % (pop_size * 5) == 0:
                logger.info("Progress: %d/%d trials", completed, n_trials)

        return hv_history

    def validate_solution(
        self,
        solution: ParetoSolution,
        profile: str | BenchmarkProfile,
        n_students: int = 500,
        seeds: tuple[int, ...] | None = None,
        *,
        benchmark_seeds: tuple[int, ...] | None = None,
    ) -> tuple[float, float, float, float]:
        """Validate on the first three unused simulator seeds or an explicit list.

        Returns (dropout_mean, dropout_std, gpa_mean, gpa_std).
        Runs sequentially — pool overhead exceeds benefit for few seeds.

        Raises:
            UndefinedMetricError: If a seed's run has no mean GPA. A mean over
                the remaining seeds would describe another design, so no seed
                is left out.
        """
        from ..benchmarks.profiles import PROFILES

        if isinstance(profile, str):
            resolved = PROFILES[profile]
        else:
            resolved = profile
        fixed = self._build_fixed_overrides(resolved)

        holdout = _holdout((solution,), resolved, benchmark_seeds, seeds, "validation_seeds")
        dropouts: list[float] = []
        gpas: list[float] = []
        for s in holdout.seeds:
            overrides = {**fixed, **solution.params}
            result = run_simulation_with_overrides(
                overrides=overrides,
                n_students=n_students,
                seed=s,
                default_config=resolved.persona_config,
                calibration_mode=True,
            )
            (gpa,) = require_metrics(
                result, ("mean_gpa",), f"the validation run at seed {s} ({n_students} students)",
            )
            dropouts.append(result["dropout_rate"])
            gpas.append(gpa)

        return (
            float(np.mean(dropouts)),
            float(np.std(dropouts)),
            float(np.mean(gpas)),
            float(np.std(gpas)),
        )

    def reevaluate_pareto_front(
        self,
        pareto_front: tuple[ParetoSolution, ...],
        profile: str | BenchmarkProfile,
        n_students: int = 2000,
        seeds: tuple[int, ...] | None = None,
        *,
        benchmark_seeds: tuple[int, ...] | None = None,
    ) -> ParetoResult:
        """Re-evaluate each Pareto solution at higher N and re-select knee-point.

        Use the first three unused simulator seeds or an explicit list.
        Produces cleaner objective values by averaging over multiple seeds
        with a larger population, reducing Monte Carlo noise in knee-point
        selection. Only non-dominated solutions under the new errors remain
        on the returned front. All simulations count towards n_evaluations.

        Raises:
            UndefinedMetricError: If a run has no mean GPA or no mean
                engagement. No seed and no solution is left out.
        """
        from ..benchmarks.profiles import PROFILES

        if isinstance(profile, str):
            resolved = PROFILES[profile]
            profile_name = profile
        else:
            resolved = profile
            profile_name = resolved.name

        target_dropout = resolved.reference_stats.dropout_rate
        target_gpa = resolved.reference_stats.gpa_mean
        fixed = self._build_fixed_overrides(resolved)

        holdout = _holdout(pareto_front, resolved, benchmark_seeds, seeds, "reevaluation_seeds")
        cleaned: list[ParetoSolution] = []
        for sol in pareto_front:
            dropouts: list[float] = []
            gpas: list[float] = []
            engagements: list[float] = []
            for s in holdout.seeds:
                overrides = {**fixed, **sol.params}
                result = run_simulation_with_overrides(
                    overrides=overrides,
                    n_students=n_students,
                    seed=s,
                    default_config=resolved.persona_config,
                    calibration_mode=True,
                )
                gpa, engagement = require_metrics(
                    result, _TRIAL_MEANS,
                    f"the re-evaluation at seed {s} ({n_students} students)",
                )
                dropouts.append(result["dropout_rate"])
                gpas.append(gpa)
                engagements.append(engagement)

            mean_d = float(np.mean(dropouts))
            mean_g = float(np.mean(gpas))
            mean_e = float(np.mean(engagements))
            cleaned.append(ParetoSolution(
                params=sol.params,
                dropout_error=abs(mean_d - target_dropout),
                gpa_error=abs(mean_g - target_gpa),
                achieved_dropout=mean_d,
                achieved_gpa=mean_g,
                achieved_engagement=mean_e,
                training_seeds=holdout.training,
                reevaluation_seeds=holdout.reevaluation + holdout.seeds,
                benchmark_seeds=holdout.benchmark,
                training_seeds_incomplete=holdout.incomplete,
            ))

        cleaned_front, knee = pareto_front_and_knee(tuple(cleaned))
        logger.info(
            "Re-evaluation complete: %d solutions, knee dropout_err=%.4f gpa_err=%.4f",
            len(cleaned_front), knee.dropout_error, knee.gpa_error,
        )

        return ParetoResult(
            profile_name=profile_name,
            pareto_front=cleaned_front,
            knee_point=knee,
            n_evaluations=len(pareto_front) * len(holdout.seeds),
            parameter_names=tuple(sorted(pareto_front[0].params.keys())) if pareto_front else (),
        )

    def _build_fixed_overrides(
        self, profile: BenchmarkProfile,
    ) -> dict[str, float]:
        """Lock config.* and inst.* params to profile values.

        Uses type(val) is float (not isinstance) to exclude bool fields,
        since bool is a subclass of int in Python.
        """
        overrides: dict[str, float] = {}
        for f in fields(profile.persona_config):
            val = getattr(profile.persona_config, f.name)
            if type(val) is float:
                overrides[f"config.{f.name}"] = val
        for f in fields(profile.institutional_config):
            val = getattr(profile.institutional_config, f.name)
            if type(val) is float:
                overrides[f"inst.{f.name}"] = val
        return overrides

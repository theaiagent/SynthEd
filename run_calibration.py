#!/usr/bin/env python
"""Run NSGA-II calibration for the default benchmark profile.

Usage:
    python run_calibration.py                    # Full run
    python run_calibration.py --quick            # Smaller screening and search budgets
    python run_calibration.py --profile default  # Single profile (only 'default' available)
    python run_calibration.py --screen-at-optimizer-profile  # Hold the optimizer context fixed
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import time
from dataclasses import asdict
from itertools import combinations
from pathlib import Path

from synthed.analysis._calibration_seeds import CalibrationSeedPlan, calibration_seed_plan, stage_seeds
from synthed.analysis.nsga2_calibrator import NSGAIICalibrator, select_nsga2_parameters
from synthed.analysis.pareto_utils import ParetoSolution, compare_knee_points
from synthed.analysis.sobol_sensitivity import (
    DEFAULT_SOBOL_SEEDS, INTERVAL_SCOPE, SobolAnalyzer, SobolRanking,
)
from synthed.benchmarks.profiles import PROFILES

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

PROFILE_NAMES = ["default"]

CALIBRATION_SEEDS = (42, 2024)

GPA_FORCE_INCLUDE = frozenset({
    "grading.grade_floor",
    "engine._ASSIGN_GPA_WEIGHT",
    "engine._EXAM_GPA_WEIGHT",
})

OUTPUT_DIR = Path("calibration_output")


def run_sobol(
    n_students: int, seed: int | None = None, n_workers: int = 1, n_samples: int = 128,
    *, sample_seed: int | None = None, seeds: tuple[int, ...] | None = None,
    optimizer_profile: str | None = None,
) -> list[SobolRanking]:
    """Run single Sobol analysis and return dropout rankings."""
    t0 = time.time()
    if seed is not None:
        if seeds is not None:
            raise ValueError("Provide either seed or seeds")
        seeds = (seed,)
    analyzer = SobolAnalyzer(
        n_students=n_students, seeds=seeds, n_workers=n_workers, sample_seed=sample_seed,
        optimizer_profile=optimizer_profile,
    )
    logger.info(
        "Running Sobol analysis (n_students=%d, n_samples=%d, n_workers=%d, seeds=%s, sample_seed=%d)",
        n_students, n_samples, n_workers, analyzer.seeds, analyzer.sample_seed,
    )
    results = analyzer.run(n_samples=n_samples)
    dropout_result = next(r for r in results if r.metric == "dropout_rate")
    rankings = analyzer.rank(dropout_result)
    logger.info("Sobol complete in %.1fs, %d parameters ranked", time.time() - t0, len(rankings))
    return rankings


def calibrate_profile(
    cal: NSGAIICalibrator,
    profile_name: str,
    rankings: list[SobolRanking],
    pop_size: int,
    n_trials: int,
    sobol_top_n: int,
    quick_mode: bool = False,
    *,
    plan: CalibrationSeedPlan | None = None,
) -> dict:
    """Without an explicit plan, the external screen's seeds remain unknown."""
    if plan is not None and quick_mode != (not plan.reevaluation_seeds):
        raise ValueError("quick_mode must agree with the re-evaluation seed plan")
    benchmark = plan.benchmark_seeds if plan else (PROFILES[profile_name].seed,)
    reevaluation = plan.reevaluation_seeds if plan else None
    logger.info("=" * 60)
    logger.info("Calibrating: %s", profile_name)
    logger.info("=" * 60)

    t0 = time.time()
    result = cal.run(
        profile=profile_name,
        pop_size=pop_size,
        n_trials=n_trials,
        sobol_rankings=rankings,
        sobol_top_n=sobol_top_n,
        force_include=GPA_FORCE_INCLUDE,
        training_seeds=plan.training_seeds if plan else None,
        benchmark_seeds=benchmark,
    )
    cal_time = time.time() - t0

    # Select the knee on cohorts outside the screen and both searches.
    if not quick_mode:
        logger.info("Re-evaluating Pareto front (n=2000, seeds=%s)...", reevaluation)
        reeval_result = cal.reevaluate_pareto_front(
            pareto_front=result.pareto_front,
            profile=profile_name,
            n_students=2000,
            seeds=reevaluation,
            benchmark_seeds=benchmark,
        )
        knee_for_validation = reeval_result.knee_point
    else:
        knee_for_validation = result.knee_point

    # Validate
    validation_n = 1000
    training = plan.training_seeds if plan else knee_for_validation.training_seeds
    selection = plan.reevaluation_seeds if plan else knee_for_validation.reevaluation_seeds
    validation_seeds = plan.validation_seeds if plan else stage_seeds(
        None, "validation_seeds", excluded=training + selection + benchmark + (42,), size=10,
    )
    logger.info("Validating knee-point (n=%d, %d seeds)...", validation_n, len(validation_seeds))
    d_mean, d_std, g_mean, g_std = cal.validate_solution(
        knee_for_validation,
        profile=profile_name,
        n_students=validation_n,
        seeds=validation_seeds,
        benchmark_seeds=benchmark,
    )

    profile = PROFILES[profile_name]
    lo, hi = profile.expected_dropout_range

    summary = {
        "profile": profile_name,
        "pareto_size": len(result.pareto_front),
        "n_evaluations": result.n_evaluations,
        "calibration_time_s": round(cal_time, 1),
        "knee_point": {
            "training_seeds": training,
            "training_seeds_incomplete": knee_for_validation.training_seeds_incomplete,
            "reevaluation_seeds": selection,
            "benchmark_seeds": benchmark,
            "dropout_error": round(knee_for_validation.dropout_error, 4),
            "gpa_error": round(knee_for_validation.gpa_error, 4),
            "achieved_dropout": round(knee_for_validation.achieved_dropout, 4),
            "achieved_gpa": round(knee_for_validation.achieved_gpa, 4),
            "achieved_engagement": round(knee_for_validation.achieved_engagement, 4),
            "params": {k: round(v, 6) for k, v in knee_for_validation.params.items()},
        },
        "validation": {
            "seeds": validation_seeds,
            "dropout_mean": round(d_mean, 4),
            "dropout_std": round(d_std, 4),
            "gpa_mean": round(g_mean, 4),
            "gpa_std": round(g_std, 4),
            "in_range": lo <= d_mean <= hi,
            "expected_range": [lo, hi],
        },
        "parameter_names": list(result.parameter_names),
        "hv_history": list(result.hv_history),
    }

    logger.info(
        "Result: Pareto=%d, knee dropout=%.1f%% (target %.0f%%-%.0f%%), "
        "gpa=%.2f, validation=%.1f%%+/-%.1f%%",
        len(result.pareto_front),
        knee_for_validation.achieved_dropout * 100,
        lo * 100, hi * 100,
        knee_for_validation.achieved_gpa,
        d_mean * 100, d_std * 100,
    )
    return summary


def _knee_solution(knee: dict) -> ParetoSolution:
    """Rebuild a knee-point solution from its saved summary."""
    return ParetoSolution(
        params=knee["params"],
        dropout_error=knee["dropout_error"],
        gpa_error=knee["gpa_error"],
        achieved_dropout=knee["achieved_dropout"],
        achieved_gpa=knee["achieved_gpa"],
        achieved_engagement=knee["achieved_engagement"],
        training_seeds=tuple(knee.get("training_seeds", ())),
        reevaluation_seeds=tuple(knee.get("reevaluation_seeds", ())),
        benchmark_seeds=tuple(knee.get("benchmark_seeds", ())),
        training_seeds_incomplete=knee.get("training_seeds_incomplete", False),
    )


def main():
    parser = argparse.ArgumentParser(description="NSGA-II benchmark calibration")
    parser.add_argument("--quick", action="store_true", help="Quick test run")
    parser.add_argument("--profile", type=str, help="Profile name (default: 'default')")
    parser.add_argument(
        "--screen-at-optimizer-profile", action="store_true",
        help="Screen only searchable parameters with the optimizer's fixed persona and institutional settings.",
    )
    parser.add_argument("--workers", type=int, default=1,
                        help="Parallel workers (capped at CPU count)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--seed", dest="seeds", nargs=1, type=int, metavar="SEED",
                       help="Use one simulator seed. This ST estimate contains seed noise.")
    group.add_argument("--seeds", nargs="+", type=int, metavar="SEED",
                       help="Distinct Sobol simulator seeds (default: 42 7 123). The first also seeds "
                            "the bootstrap, default design and quick optimization.")
    parser.set_defaults(seeds=DEFAULT_SOBOL_SEEDS)
    parser.add_argument("--sample-seed", type=int, default=None,
                        help="Override only the Sobol design seed (defaults to the first simulator seed).")
    parser.add_argument("--optimizer-seeds", nargs="+", type=int,
                        help="Search seeds (default 42 2024, or the first Sobol seed in quick mode).")
    parser.add_argument("--reevaluation-seeds", nargs="+", type=int,
                        help="Pareto selection cohorts (default first three unused, full mode only).")
    parser.add_argument("--validation-seeds", nargs="+", type=int,
                        help="Final cohorts (default first ten unused after selection).")
    parser.add_argument("--benchmark-seeds", nargs="+", type=int,
                        help="Reserve these cohorts for separate benchmarks (default profile seed).")
    args = parser.parse_args()
    args.workers = max(1, min(args.workers, os.cpu_count() or 8))

    if args.quick:
        n_students, pop_size, n_trials, sobol_top_n, sobol_n_samples = 100, 20, 500, 10, 128
    else:
        n_students, pop_size, n_trials, sobol_top_n, sobol_n_samples = 500, 200, 62_000, 20, 512

    profiles = [args.profile] if args.profile else PROFILE_NAMES
    if args.screen_at_optimizer_profile and len(profiles) != 1:
        parser.error("--screen-at-optimizer-profile requires a single profile. Use --profile NAME.")
    optimizer_profile = profiles[0] if args.screen_at_optimizer_profile else None
    for name in profiles:
        if name not in PROFILES:
            parser.error(f"Unknown profile {name!r}")
    seeds = tuple(args.seeds)
    defaults = (seeds[0],) if args.quick else CALIBRATION_SEEDS
    try:
        plan = calibration_seed_plan(
            sobol_seeds=seeds,
            optimizer_seeds=tuple(args.optimizer_seeds or defaults),
            benchmark_seeds=tuple(args.benchmark_seeds or dict.fromkeys(PROFILES[name].seed for name in profiles)),
            quick=args.quick,
            reevaluation_seeds=tuple(args.reevaluation_seeds) if args.reevaluation_seeds else None,
            validation_seeds=tuple(args.validation_seeds) if args.validation_seeds else None,
        )
    except ValueError as exc:
        parser.error(str(exc))
    OUTPUT_DIR.mkdir(exist_ok=True)

    # Step 1: Sobol (once)
    sample_seed = seeds[0] if args.sample_seed is None else args.sample_seed
    rankings = run_sobol(n_students=n_students, seeds=seeds, n_workers=args.workers,
                         n_samples=sobol_n_samples, sample_seed=sample_seed,
                         optimizer_profile=optimizer_profile)
    selected = {p.name for p in select_nsga2_parameters(
        rankings, top_n=sobol_top_n, force_include=GPA_FORCE_INCLUDE,
    )}
    sobol = {
        "seed": seeds[0],
        "seeds": seeds,
        "sample_seed": sample_seed,
        "estimator": "single_seed" if len(seeds) == 1 else "cross_seed",
        "contains_seed_noise": len(seeds) == 1,
        "interval_scope": INTERVAL_SCOPE,
        "dropout_ranking": [
            {**asdict(row), "selected": row.parameter in selected} for row in rankings
        ],
    }

    if optimizer_profile is not None:
        sobol["optimizer_profile"] = optimizer_profile

    # Step 2: Calibrate each profile with replicated seeds
    calibration_seeds = plan.optimizer_seeds
    seed_knee_points: dict[str, dict] = {}
    # Top-level seed is the optimizer seed. Preserve the shared Sobol design
    # and its ranking even if a later calibration fails for a profile.
    all_results: list[dict] = []

    for cal_seed in calibration_seeds:
        logger.info("=" * 60)
        logger.info("NSGA-II seed: %d", cal_seed)
        logger.info("=" * 60)

        cal = NSGAIICalibrator(n_students=n_students, seed=cal_seed, n_workers=args.workers)
        total_t0 = time.time()

        for name in profiles:
            try:
                summary = calibrate_profile(
                    cal, name, rankings, pop_size, n_trials, sobol_top_n,
                    quick_mode=args.quick, plan=plan,
                )
                summary["seed_plan"] = asdict(plan)
                summary["seed"] = cal_seed
                summary["sobol"] = sobol
                knee = summary["knee_point"]
                out_file = OUTPUT_DIR / f"nsga2_{name}_seed{cal_seed}.json"
                out_file.write_text(json.dumps(summary, indent=2, allow_nan=False))
                seed_knee_points.setdefault(name, {})[cal_seed] = knee
                all_results.append(summary)
                logger.info("Saved: %s", out_file)

            except Exception as e:
                logger.error("Failed to calibrate %s (seed=%d): %s", name, cal_seed, e)
                all_results.append({
                    "seed": cal_seed, "profile": name, "sobol": sobol,
                    "seed_plan": asdict(plan), "error": str(e),
                })

        total_time = time.time() - total_t0
        logger.info("Seed %d complete (%.1f min)", cal_seed, total_time / 60)

    # Compare knee-points across seeds (if replicated)
    if len(calibration_seeds) > 1:
        logger.info("=" * 60)
        logger.info("KNEE-POINT COMPARISON")
        logger.info("=" * 60)
        for name, knees in seed_knee_points.items():
            for first, second in combinations(sorted(knees), 2):
                sol_a = _knee_solution(knees[first])
                sol_b = _knee_solution(knees[second])
                dist = compare_knee_points(sol_a, sol_b)
                # The 0.1 threshold is informational, not a release gate. The model
                # is non-identifiable by construction (20 free params x 2 objectives
                # = 18-D null space); cross-seed parameter scatter is expected even
                # when output-level metrics match. See docs/CALIBRATION_METHODOLOGY.md
                # sec.7 (Limitations & Identifiability).
                status = "within informational threshold" if dist < 0.1 else "above informational threshold (expected for non-identifiable model)"
                logger.info("  %s: knee-point distance (%d, %d)=%.4f — %s", name, first, second, dist, status)

    # Save combined
    combined = OUTPUT_DIR / "nsga2_all_profiles.json"
    combined.write_text(json.dumps(all_results, indent=2, allow_nan=False))
    logger.info("Combined results: %s", combined)


if __name__ == "__main__":
    main()

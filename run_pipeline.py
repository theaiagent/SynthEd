#!/usr/bin/env python3
"""
SynthEd — Quick start script.

Usage:
    python run_pipeline.py                     # Default: 200 students, no LLM
    python run_pipeline.py --n 500             # 500 students
    python run_pipeline.py --n 100 --llm       # 100 students with LLM enrichment
    python run_pipeline.py --config configs/default.json
    python run_pipeline.py --benchmark         # Run default benchmark profile
    python run_pipeline.py --benchmark --benchmark-profile default
"""

import argparse
import json
import sys
from pathlib import Path

from synthed.utils.log_config import configure_logging

from synthed.agents.persona import PersonaConfig
from synthed.simulation.enrollment import EnrollmentConfig
from synthed.simulation.semester import SemesterCarryOverConfig
from synthed.validation import ReferenceStatistics
from synthed.validation.report_contract import validation_summary
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig, persona_from_settings


def _cli_confirm(warning: str) -> bool:
    """Prompt user for confirmation when estimated cost exceeds threshold."""
    response = input(f"\nWARNING: {warning}\nProceed? [y/N]: ")
    return response.strip().lower() in ("y", "yes")


def _count_exported_files(exported: dict) -> int:
    """Count exported CSV files; the OULAD entry holds one path per table."""
    return sum(len(entry) if isinstance(entry, dict) else 1 for entry in exported.values())


_DEFAULT_N_STUDENTS = 200
_DEFAULT_SEED = 42
_DEFAULT_LLM_MODEL = "gpt-4o-mini"


def _resolve_setting(cli_value, file_settings: dict, key: str, default):
    """Pick a run setting: a value given on the command line, else the config file, else the default."""
    if cli_value is not None:
        return cli_value
    return file_settings.get(key, default)


def _enrollment_settings(profile: dict, simulation: dict, *, new_run: bool) -> tuple[bool, EnrollmentConfig]:
    """Read the switch and the institutional policy without hiding conflicting settings."""
    for key in ("model_enrollment", "enrollment_config"):
        if key in profile and key in simulation:
            raise ValueError(f"specify {key} only once, at the top level or in simulation")
    for key in ("return_threshold", "removal_after"):
        if key in profile or key in simulation:
            raise ValueError(f"misplaced {key}. Use enrollment_config.{key}")
    enabled = simulation.get("model_enrollment", profile.get("model_enrollment", new_run))
    if not isinstance(enabled, bool):
        raise ValueError("model_enrollment must be a boolean")
    settings = profile.get("enrollment_config", simulation.get("enrollment_config", {}))
    if not isinstance(settings, dict):
        raise ValueError("enrollment_config must be an object")
    return enabled, EnrollmentConfig(**settings)


def main():
    parser = argparse.ArgumentParser(description="SynthEd: Synthetic Educational Data Generator")
    parser.add_argument("--n", type=int, default=None, help="Number of students (default: 200)")
    parser.add_argument("--seed", type=int, default=None, help="Random seed (default: 42, or the profile seed for benchmarks)")
    parser.add_argument("--output", type=str, default="./output", help="Output directory")
    parser.add_argument(
        "--llm", action=argparse.BooleanOptionalAction, default=None,
        help="Enable LLM enrichment (requires OPENAI_API_KEY); --no-llm disables it (default: off)",
    )
    parser.add_argument("--model", type=str, default=None, help="LLM model (default: gpt-4o-mini)")
    parser.add_argument(
        "--base-url", type=str, default=None,
        help="OpenAI-compatible API base URL (e.g., http://localhost:11434/v1 for Ollama)",
    )
    parser.add_argument(
        "--config", type=str, default=None,
        help="Path to JSON config file; --n, --seed, --llm/--no-llm and --model override its values",
    )
    parser.add_argument("--verbose", action="store_true", help="Enable verbose/debug logging")
    parser.add_argument(
        "--target-dropout", type=float, nargs=2, metavar=("LOWER", "UPPER"),
        help="Target dropout range, e.g. --target-dropout 0.40 0.60",
    )
    parser.add_argument(
        "--cost-threshold", type=float, default=1.0,
        help="LLM cost warning threshold in USD (default: 1.0)",
    )
    parser.add_argument(
        "--names", action="store_true",
        help="Generate culturally diverse student names (default: ID-only)",
    )
    parser.add_argument(
        "--oulad", action="store_true",
        help="Export OULAD-compatible 7-table format alongside standard output",
    )
    parser.add_argument(
        "--benchmark", action="store_true",
        help="Run benchmark profiles and generate comparison report",
    )
    parser.add_argument(
        "--benchmark-profile", type=str, default=None,
        help="Run a specific benchmark profile (available: 'default')",
    )
    args = parser.parse_args()

    # Check settings before either run mode can write output.
    try:
        config_data = json.loads(Path(args.config).read_text()) if args.config is not None else {}
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        parser.error(f"--config: cannot read JSON profile {args.config!r}: {exc}")
    if not isinstance(config_data, dict):
        parser.error("--config must contain a JSON object")
    sim_config = config_data.get("simulation", {})
    if not isinstance(sim_config, dict):
        parser.error(f"--config: 'simulation' must be an object, got {type(sim_config).__name__}")
    try:
        model_enrollment, enrollment_config = _enrollment_settings(config_data, sim_config, new_run=args.config is None)
    except (TypeError, ValueError) as exc:
        parser.error(f"--config: {exc}")
    if config_data.get("target_dropout_range") is not None or sim_config.get("target_dropout_range") is not None:
        parser.error("Use --target-dropout for targeting with model_enrollment or the legacy model")
    if args.benchmark and args.target_dropout is not None:
        parser.error("Benchmark profiles assess a fixed range and cannot use --target-dropout")

    configure_logging(verbose=args.verbose)

    # Benchmark mode
    if args.benchmark:
        from synthed.benchmarks.generator import BenchmarkGenerator
        gen = BenchmarkGenerator(seed=args.seed, model_enrollment=model_enrollment)
        out = args.output if args.output != "./output" else "./benchmarks"

        print("=" * 60)
        print("  SynthEd Benchmark Runner")
        print("=" * 60)

        if args.benchmark_profile:
            print(f"  Profile: {args.benchmark_profile}")
            print(f"  Output: {out}/{args.benchmark_profile}")
            print("=" * 60 + "\n")
            report = gen.generate(args.benchmark_profile, output_dir=f"{out}/{args.benchmark_profile}")
            bv = report["benchmark_validation"]
            sim = report["simulation_summary"]
            print(f"\n  Dropout: {sim['dropout_rate']:.1%} (expected {bv['expected_dropout_range'][0]:.0%}-{bv['expected_dropout_range'][1]:.0%})")
            gpa = sim.get("mean_final_gpa")
            print(f"  GPA: {gpa:.2f}" if gpa is not None else "  GPA: N/A")
            print(f"  In range: {'YES' if bv['in_expected_range'] else 'NO'}")
        else:
            print(f"  Profiles: {len(BenchmarkGenerator.list_profiles())}")
            print(f"  Output: {out}")
            print("=" * 60 + "\n")
            md = gen.generate_report(output_dir=out)
            print(md)

        print("\n" + "=" * 60)
        print("  Benchmark complete.")
        print("=" * 60)
        return

    # Apply profile settings to a standard run.
    carry_over = None
    if args.config is not None:
        config_kwargs = config_data.get("persona_config", {})
        if args.names:
            config_kwargs["generate_names"] = True
        persona_config = persona_from_settings(config_kwargs)
        reference_stats = ReferenceStatistics(**config_data.get("reference_statistics", {}))
        if "n_semesters" in config_data:
            sys.stderr.write(
                f"WARNING: {args.config}: Ignoring top-level n_semesters. Use simulation.n_semesters.\n"
            )
        if "carry_over_config" in sim_config:
            sys.stderr.write(
                f"WARNING: {args.config}: Ignoring simulation.carry_over_config. "
                "Use top-level carry_over_config.\n"
            )
        settings = config_data.get("carry_over_config")
        if settings is not None:
            if not isinstance(settings, dict):
                parser.error("--config: 'carry_over_config' must be an object or null")
            try:
                carry_over = SemesterCarryOverConfig(**settings)
            except (TypeError, ValueError) as exc:
                parser.error(f"--config: carry_over_config: {exc}")
        if "semester_weeks" in sim_config:
            print(
                f"WARNING: {args.config}: simulation.semester_weeks is not read and has no "
                f"effect; the semester length comes from the environment "
                f"(ODLEnvironment.total_weeks in the Python API).",
                file=sys.stderr,
            )
    else:
        persona_config = PersonaConfig(generate_names=args.names)
        reference_stats = ReferenceStatistics()
    n_semesters = sim_config.get("n_semesters", 1)
    if isinstance(n_semesters, bool) or not isinstance(n_semesters, int) or n_semesters < 1:
        parser.error("--config: simulation.n_semesters must be a positive integer")
    if args.oulad and n_semesters != 1:
        parser.error("--oulad requires simulation.n_semesters=1")
    n_students = _resolve_setting(args.n, sim_config, "n_students", _DEFAULT_N_STUDENTS)
    seed = _resolve_setting(args.seed, sim_config, "seed", _DEFAULT_SEED)
    use_llm = _resolve_setting(args.llm, sim_config, "use_llm", False)
    llm_model = _resolve_setting(args.model, sim_config, "llm_model", _DEFAULT_LLM_MODEL)

    # Parse and validate target dropout range from CLI
    target_dropout_range = None
    if args.target_dropout:
        lo, hi = args.target_dropout
        if not (0.0 < lo < hi < 1.0):
            parser.error(
                f"--target-dropout: expected 0 < LOWER < UPPER < 1, got {lo} {hi}"
            )
        target_dropout_range = (lo, hi)

    print("=" * 60)
    print("  SynthEd: Agent-Based Synthetic Educational Data Generator")
    print("=" * 60)
    print(f"  Students: {n_students} | Seed: {seed} | LLM: {'ON' if use_llm else 'OFF'} | Names: {'ON' if args.names else 'OFF'} | OULAD: {'ON' if args.oulad else 'OFF'}")
    if target_dropout_range:
        print(f"  Target dropout: {target_dropout_range[0]:.0%}-{target_dropout_range[1]:.0%}")
    print(f"  Output: {args.output}")
    print("=" * 60 + "\n")

    config = PipelineConfig(
        persona_config=persona_config,
        reference_stats=reference_stats,
        output_dir=args.output,
        llm_model=llm_model,
        llm_base_url=args.base_url,
        use_llm=use_llm,
        seed=seed,
        n_semesters=n_semesters,
        model_enrollment=model_enrollment,
        enrollment_config=enrollment_config,
        carry_over_config=carry_over,
        target_dropout_range=target_dropout_range,
        cost_threshold=args.cost_threshold,
        export_oulad=args.oulad,
    )
    pipeline = SynthEdPipeline(
        config=config, confirm_callback=_cli_confirm if use_llm else None,
    )

    report = pipeline.run(n_students=n_students, enrich_personas=use_llm)

    # Print summary
    print("\n" + "=" * 60)
    print("  SUMMARY")
    print("=" * 60)
    sim = report.get("simulation_summary", {})
    val = validation_summary(report.get("validation", {}))
    print(f"  Population: {n_students} students")
    print(f"  Exported CSV files: {_count_exported_files(report.get('exported_files', {}))}")
    print(f"  Dropout rate: {sim.get('dropout_rate', 0):.1%}")
    if model_enrollment:
        for row in report["semester_summary"]:
            sys.stdout.write(
                f"  Semester {row['semester']}: enrolled={row['enrolled']}, "
                f"not_registered={row['not_registered']}, withdrawn={row['withdrawn']}, "
                f"removed={row['removed']}, returned={row['returned']}, "
                f"current dropout={row['dropouts']} ({row['dropout_rate']:.1%}), "
                f"ever left={row['ever_left']} ({row['ever_left_rate']:.1%})\n"
            )
        if note := report.get("validation", {}).get("enrollment_note"):
            sys.stdout.write(f"  {note}\n")
    if "dropout_targeting" in report:
        dt = report["dropout_targeting"]
        lo, hi = dt["target_range"]
        actual = sim.get("dropout_rate", 0)
        in_range = lo <= actual <= hi
        print(f"  Target range: {lo:.0%}-{hi:.0%} ({'HIT' if in_range else 'MISS'})")
    print(f"  Validation: {val.get('passed', 0)}/{val['assessed_tests']} assessed tests passed; "
          f"{val['not_assessed']} not assessed; {val.get('total_tests', 0)} total")
    for level in val["by_level"]:
        print(f"    Level {level['level']} ({level['name']}): "
              f"{level['passed']}/{level['assessed_tests']} passed; "
              f"{level['not_assessed']} not assessed; {level['total_tests']} total")
    timing = report.get("timing", {})
    total_time = sum(timing.values())
    print(f"  Total time: {total_time:.1f}s")
    if report.get("llm_costs"):
        print(f"  LLM cost: ${report['llm_costs']['estimated_cost_usd']:.4f}")
    print("=" * 60)


if __name__ == "__main__":
    main()

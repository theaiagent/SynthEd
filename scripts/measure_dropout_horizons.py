"""Measure dropout using 75 training runs and 15 independent checks.

Each four-term training run supplies four prefixes. A conditional withdrawal
rate uses actual entrants. The target uses current non-enrollment or, with
--legacy, cumulative permanent withdrawals in the original cohort.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import platform
import re
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from dataclasses import asdict, replace
from importlib.metadata import version
from itertools import product
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.build_calibration_points import calibration_points, file_digest, manifest_digest
from synthed.calibration import CALIBRATION_DATA, LEGACY_CALIBRATION_DATA
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.semester import SemesterCarryOverConfig

logger = logging.getLogger(__name__)
_BASE_RATES = (0.01, 0.025, 0.05, 0.075, 0.10, 0.20, 0.30, 0.40,
               0.46, 0.50, 0.60, 0.70, 0.80, 0.90, 0.95)


def _provenance(root: Path, model_enrollment: bool = True) -> dict:
    """The lookup itself changes between training and qualification. Keep both full hashes."""
    files = [*root.joinpath("synthed").rglob("*.py"), Path(__file__).resolve(),
             root / "scripts/build_calibration_points.py", root / "run_pipeline.py"]
    hashes = {p.relative_to(root).as_posix(): file_digest(p) for p in sorted(files)}
    family = dict(hashes)
    name = "synthed/calibration.py"
    code = (root / name).read_text(encoding="utf-8")
    lookup = "CALIBRATION_DATA" if model_enrollment else "LEGACY_CALIBRATION_DATA"
    prefix, table = code.split(f"\n{lookup}: ", 1)
    _, suffix = table.split("\n)\n", 1)
    family[name] = hashlib.sha256((prefix + suffix).encode()).hexdigest()
    runtime = {"python": platform.python_version(),
               "dependencies": {p: version(p) for p in ("numpy", "scipy", "uuid-utils")}}
    return {
        "git_revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True,
        ).strip(),
        "source_sha256": hashes, "source_manifest_sha256": manifest_digest(hashes),
        "calibration_without_table_sha256": family[name], "model_sha256": manifest_digest(family),
        **runtime, "dependency_sha256": manifest_digest(runtime),
    }


def _write_checkpoint(output: Path, data: dict) -> None:
    """Publish complete JSON atomically, preserving the previous file on errors."""
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent,
                                prefix=output.name + ".", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _moments(values: list[float]) -> dict:
    """Report population moments for observed students only."""
    if not values:
        return {"n": 0, "mean": None, "std": None, "reason": "no_observations"}
    return {"n": len(values), "mean": float(np.mean(values)), "std": float(np.std(values))}


class _MeasuredPipeline(SynthEdPipeline):
    """Observe actual academic states before the ordinary production validation."""

    def _prepare_validation_data(self, students, states, network, **kwargs):
        self.prefixes = []
        last = {}
        for number, term in enumerate(kwargs["semester_states"], 1):
            last.update(term)
            self.prefixes.append({
                "at_risk": len(term),
                "dropped": sum(s.has_dropped_out for s in term.values()),
                "gpa": _moments([s.cumulative_gpa for s in last.values() if s.gpa_count]),
                "mastery": _moments([s.perceived_mastery for s in last.values() if s.perceived_mastery_count]),
                "engagement": _moments([s.weekly_engagement_history[-1] for s in term.values()
                                        if not s.has_dropped_out and s.weekly_engagement_history]),
            })
            if not self.config.model_enrollment:
                # A permanent exit remains in the student's last observed state.
                count = sum(s.has_dropped_out for s in last.values())
                self.prefixes[-1].update(semester=number, dropouts=count, dropout_rate=count / len(students))
        return super()._prepare_validation_data(students, states, network, **kwargs)


def _run(job: tuple[PipelineConfig, int, dict]) -> dict:
    """Use the pipeline's own target lookup, validation and course labels."""
    config, n, identity = job
    pipeline = _MeasuredPipeline(config=config, _calibration_mode=True)
    report = pipeline.run(n_students=n)
    validation = report["validation"]
    for row in validation["results"]:
        if row["metric"] in ("Pearson r", "Point-biserial r"):
            # The validator reports the number of complete pairs even when unassessed.
            match = re.search(r"\bn=(\d+)", row["details"])
            if not match:
                raise ValueError(f"Missing correlation sample size for {row['test']}")
            row["n"] = int(match[1])
    courses = report["simulation_summary"]["course_outcomes"]["by_semester"]
    if config.model_enrollment:
        for prefix, summary in zip(pipeline.prefixes, report["semester_summary"], strict=True):
            prefix.update(summary)
    for prefix, labels in zip(pipeline.prefixes, courses, strict=True):
        prefix["outcomes"] = labels["outcome_distribution"]
        entrants = prefix["at_risk"]
        prefix["conditional_dropout_rate"] = prefix["dropped"] / entrants if entrants else None
        if not entrants:
            prefix["conditional_reason"] = "no_entrants"
    return {**identity, "n_students": n, "semesters": pipeline.prefixes,
            "validation": validation, "validation_summary": validation["summary"],
            **({"dropout_targeting": report["dropout_targeting"]} if config.target_dropout_range else {})}


def _experiment(config: PipelineConfig, n: int, seeds: list[int], axes: dict, output: Path,
                workers: int, evidence: Path | None = None) -> None:
    """Publish partial progress safely and certify only a complete, stable grid."""
    if n < 1 or not seeds or len(set(seeds)) != len(seeds) or workers < 1:
        raise ValueError("Use a positive population, positive workers and distinct seeds")
    root = Path(__file__).resolve().parents[1]
    manifest = _provenance(root, config.model_enrollment)
    if evidence is not None:
        if output.resolve() == evidence.resolve():
            raise ValueError("Holdout output cannot overwrite training evidence")
        training = json.loads(evidence.read_text(encoding="utf-8"))
        points = calibration_points(training)
        if training["config"]["model_enrollment"] is not config.model_enrollment:
            raise ValueError("Holdout and training must use the same model_enrollment setting")
        if overlap := sorted(set(seeds) & set(training["seeds"])):
            raise ValueError(f"Holdout seeds overlap training: {overlap}")
        table = CALIBRATION_DATA if config.model_enrollment else LEGACY_CALIBRATION_DATA
        if points != table or training["n_students"] != n:
            raise ValueError("Training points or population do not match the built-in curve")
        for field in ("model_sha256", "dependency_sha256"):
            if training[field] != manifest[field]:
                raise ValueError(f"Holdout differs from training: {field}")
        axes.update(curve_evidence=evidence.name, curve_sha256=file_digest(evidence))
    jobs = []
    for value, seed in product(axes.get("base_rates", (1, 2, 4)), seeds):
        if evidence is None:
            cfg = replace(config, seed=seed, persona_config=replace(config.persona_config, dropout_base_rate=value))
            key = {"base_rate": value, "seed": seed}
        else:
            cfg = replace(config, seed=seed, n_semesters=value)
            key = {"n_semesters": value, "seed": seed}
        jobs.append((cfg, n, key))
    data = {**manifest, **axes, "n_students": n, "seeds": seeds, "workers": workers,
            "config": config.to_dict(), "resolved_carry_over": asdict(SemesterCarryOverConfig()),
            "expected_runs": len(jobs), "completed_runs": 0, "complete": False, "runs": []}
    output.parent.mkdir(parents=True, exist_ok=True)
    identity: dict = {}
    try:
        with (ProcessPoolExecutor(max_workers=workers) if workers > 1 else nullcontext()) as pool:
            results: Iterator = pool.map(_run, jobs) if pool else map(_run, jobs)
            for _, _, identity in jobs:
                result = next(results)
                if any(result[k] != v for k, v in identity.items()):
                    raise ValueError("Unexpected run identity")
                data["runs"].append(result)
                data["completed_runs"] += 1
                _write_checkpoint(output, data)
                logger.info("Completed %d/%d %s", data["completed_runs"], len(jobs), identity)
        if _provenance(root, config.model_enrollment) != manifest:
            raise ValueError("Source or dependencies changed during measurement")
        data["complete"] = True
        if evidence is None:
            calibration_points(data)
    except Exception as exc:
        data.update(complete=False, error={**identity, "reason": str(exc)})
        _write_checkpoint(output, data)
        raise
    _write_checkpoint(output, data)


def measure(n_students: int, seeds: list[int], base_rates: list[float], output: Path,
            *, workers: int = 1, model_enrollment: bool = True) -> None:
    """Train without applying a target or consulting the current curve."""
    if not base_rates or len(set(base_rates)) != len(base_rates):
        raise ValueError("Use nonempty, distinct base rates")
    config = PipelineConfig(n_semesters=4, output_dir=None, model_enrollment=model_enrollment)
    _experiment(config, n_students, seeds, {"base_rates": base_rates}, output, workers)


def validate_targets(n_students: int, seeds: list[int], target_range: tuple[float, float],
                     curve_evidence: Path, output: Path, *, workers: int = 1,
                     model_enrollment: bool = True) -> None:
    """Qualify the built-in curve independently, using evidence only for verification."""
    config = PipelineConfig(output_dir=None, target_dropout_range=target_range, model_enrollment=model_enrollment)
    _experiment(config, n_students, seeds, {"target_range": target_range}, output, workers, curve_evidence)


def main() -> None:
    """Parse the reproducible measurement design and write its evidence file."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n-students", type=int, default=500)
    parser.add_argument("--seeds", type=int, nargs="+", default=list(range(42, 47)))
    parser.add_argument("--base-rates", type=float, nargs="+", default=list(_BASE_RATES))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--target-range", type=float, nargs=2)
    parser.add_argument("--curve-evidence", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--legacy", action="store_true", help="Measure cumulative permanent withdrawals")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logger.setLevel(logging.INFO)
    if args.target_range is not None:
        if args.curve_evidence is None:
            parser.error("--target-range requires --curve-evidence")
        validate_targets(args.n_students, args.seeds, tuple(args.target_range), args.curve_evidence, args.output,
                         workers=args.workers, model_enrollment=not args.legacy)
    else:
        measure(args.n_students, args.seeds, args.base_rates, args.output,
                workers=args.workers, model_enrollment=not args.legacy)


if __name__ == "__main__":
    main()

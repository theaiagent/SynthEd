"""Validate training evidence and print proposed points without editing the model."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import sys
from itertools import product
from pathlib import Path

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from synthed.calibration import CalibrationPoint

logger = logging.getLogger(__name__)


def file_digest(path: Path) -> str:
    """Hash UTF-8 text with normalized line endings on every platform."""
    return hashlib.sha256(path.read_text(encoding="utf-8").encode()).hexdigest()


def manifest_digest(values: dict) -> str:
    """Fingerprint sorted metadata independently of its field order."""
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def calibration_points(data: dict) -> tuple[CalibrationPoint, ...]:
    """Return equally weighted cohort means for the four observed horizons."""
    if data.get("complete") is not True or data.get("error"):
        raise ValueError("A completed training measurement is required")
    hashes = data.get("source_sha256")
    if (not isinstance(hashes, dict) or not hashes or not data.get("dependencies")
            or not data.get("git_revision") or not data.get("python")
            or not all(re.fullmatch("[0-9a-f]{64}", str(h))
                       for h in [*hashes.values(), data.get("model_sha256"), data.get("dependency_sha256")])):
        raise ValueError("Missing or invalid source and dependency manifest")
    required = {"synthed/calibration.py", "synthed/pipeline.py", "synthed/simulation/engine.py",
                "run_pipeline.py", "scripts/build_calibration_points.py", "scripts/measure_dropout_horizons.py"}
    if not required.issubset(hashes) or not {"numpy", "scipy", "uuid-utils"}.issubset(data["dependencies"]):
        raise ValueError("Incomplete model or dependency manifest")
    runtime = {field: data[field] for field in ("python", "dependencies")}
    stripped = data.get("calibration_without_table_sha256")
    if not isinstance(stripped, str) or not re.fullmatch("[0-9a-f]{64}", stripped):
        raise ValueError("Missing calibration source fingerprint")
    family = {**hashes, "synthed/calibration.py": stripped}
    if (manifest_digest(runtime) != data["dependency_sha256"]
            or manifest_digest(hashes) != data.get("source_manifest_sha256")
            or manifest_digest(family) != data["model_sha256"]):
        raise ValueError("Inconsistent source or dependency fingerprints")
    rates, seeds = data.get("base_rates", []), data.get("seeds", [])
    expected = set(product(rates, seeds))
    runs, n = data.get("runs", []), data.get("n_students")
    if (type(n) is not int or n < 1 or not expected or len(expected) != len(rates) * len(seeds)
            or len(runs) != len(expected) or data.get("expected_runs") != len(expected)
            or data.get("completed_runs") != len(expected)
            or {(r.get("base_rate"), r.get("seed")) for r in runs} != expected):
        raise ValueError("Missing or duplicate training runs")
    enrollment = data.get("config", {}).get("model_enrollment")
    if type(enrollment) is not bool:
        raise ValueError("Training evidence must specify model_enrollment")
    for run in runs:
        terms = run.get("semesters", [])
        validation = run.get("validation", {})
        if (run.get("n_students") != n or [t.get("semester") for t in terms] != [1, 2, 3, 4]
                or not validation.get("results")
                or validation.get("summary", {}).get("total_tests") != len(validation["results"])):
            raise ValueError("Incomplete semester or validation evidence")
        cumulative = 0
        for row in terms:
            if not enrollment:
                dropped = row.get("dropped")
                if (type(dropped) is not int or not 0 <= dropped <= n - cumulative
                        or type(row.get("at_risk")) is not int or row["at_risk"] != n - cumulative
                        or "enrolled" in row or type(row.get("dropout_rate")) not in (int, float)
                        or type(row.get("dropouts")) is not int or row["dropouts"] != cumulative + dropped
                        or row.get("dropout_rate") != row["dropouts"] / n):
                    raise ValueError("Inconsistent cumulative withdrawal counts")
                cumulative += dropped
                continue
            counts = [row.get(k) for k in ("enrolled", "withdrawn", "not_registered", "removed")]
            if (any(type(c) is not int or c < 0 for c in counts) or sum(counts) != n
                    or row.get("dropouts") != n - counts[0] or row.get("dropout_rate") != row["dropouts"] / n):
                raise ValueError("Inconsistent enrollment counts")
    return tuple(
        CalibrationPoint(term, rate,
                         sum(r["semesters"][term - 1]["dropouts"] for r in runs if r["base_rate"] == rate)
                         / (n * len(seeds)), n, len(seeds))
        for term in range(1, 5) for rate in sorted(rates)
    )


def main() -> None:
    """Emit only the proposed Python rows and the measurement fingerprint."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    data = json.loads(args.evidence.read_text(encoding="utf-8"))
    points = calibration_points(data)
    sys.stdout.write(f"# curve_sha256 {file_digest(args.evidence)}\n")
    for p in points:
        sys.stdout.write(f"    CalibrationPoint({p.n_semesters}, {p.dropout_base_rate!r}, "
                         f"{p.observed_dropout_rate!r}, {p.n_students}, {p.seed_count}),\n")


if __name__ == "__main__":
    main()

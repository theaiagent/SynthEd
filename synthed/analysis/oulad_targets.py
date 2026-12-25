"""
OULAD target statistics extraction for calibration.

Reads real OULAD CSV data and computes reference distributions that
the trait-based calibrator optimizes SynthEd parameters to match.

Four files are read: studentInfo.csv, assessments.csv, studentAssessment.csv
and studentVle.csv. The unit of observation is one enrollment, identified by
(code_module, code_presentation, id_student). Scores carry no module of their
own, so assessments.csv resolves which module and presentation they belong to.

Reference: Kuzilek et al. (2017). Open University Learning Analytics Dataset.
"""

from __future__ import annotations

import csv
import logging
import math
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)

EnrollmentKey = tuple[str, str, str]  # code_module, code_presentation, id_student
AssessmentOwner = tuple[str, str]     # code_module, code_presentation

# Spreadsheet exports prefix the header with a byte-order mark; this codec
# reads files with and without one.
_CSV_ENCODING: str = "utf-8-sig"

_GPA_SCALE: float = 4.0  # US 4.0 GPA scale for score→GPA conversion

_WITHDRAWN_RESULT: str = "Withdrawn"
_DISABLED_FLAG: str = "Y"
_MALE_GENDER: str = "M"

_INFO_COLUMNS: frozenset[str] = frozenset({
    "code_module", "code_presentation", "id_student", "gender", "disability", "final_result",
})
_CATALOG_COLUMNS: frozenset[str] = frozenset({
    "id_assessment", "code_module", "code_presentation",
})
_SCORE_COLUMNS: frozenset[str] = frozenset({"id_assessment", "id_student", "score"})
_VLE_COLUMNS: frozenset[str] = frozenset({
    "code_module", "code_presentation", "id_student", "date", "sum_click",
})


@dataclass(frozen=True)
class OuladTargets:
    """Reference statistics extracted from real OULAD data."""
    # Dropout
    overall_dropout_rate: float          # fraction of Withdrawn enrollments
    module_dropout_rates: dict[str, float]  # code_module → dropout rate

    # Scores (0-100 scale)
    score_mean: float
    score_std: float
    score_median: float

    # GPA equivalent (score/100 * 4.0)
    gpa_mean: float
    gpa_std: float

    # Engagement (mean daily clicks per enrollment)
    engagement_mean: float
    engagement_std: float
    engagement_median: float
    engagement_cv: float              # coefficient of variation (std/mean), scale-independent

    # Demographics
    disability_rate: float
    gender_male_rate: float
    n_students: int                   # number of selected enrollments


def extract_targets(
    oulad_dir: str | Path,
    modules: set[str] | frozenset[str] | None = None,
    *,
    presentations: set[str] | frozenset[str] | None = None,
) -> OuladTargets:
    """
    Extract calibration targets from OULAD CSV files.

    Each selected enrollment (module, presentation, student) contributes one
    score observation, the mean of its numeric scores, and one engagement
    observation, the mean clicks over its observed days. Enrollments without
    scores or clicks are left out of that distribution only.

    Args:
        oulad_dir: Path to directory containing OULAD CSV files
                   (studentInfo.csv, assessments.csv, studentAssessment.csv,
                   studentVle.csv).
        modules: Only include enrollments in these code_modules. ``None``
                 selects every module; an empty set selects nothing.
        presentations: Only include enrollments in these code_presentations,
                 combined with ``modules`` by AND. ``None`` selects every
                 presentation; an empty set selects nothing.

    Returns:
        OuladTargets with reference distributions. ``n_students`` counts the
        selected enrollments, which is also the denominator of every rate.

    Raises:
        ValueError: If a required column or assessments.csv is missing, an
            enrollment or assessment id is repeated, a score refers to an
            unknown assessment or is not finite, or the selection has no
            enrollments, no numeric scores or no engagement.
    """
    oulad_path = Path(oulad_dir)

    enrollments = _select_enrollments(
        _read_student_info(oulad_path / "studentInfo.csv"), modules, presentations,
    )
    enrollment_keys = {_enrollment_key(row) for row in enrollments}
    owners = _read_assessment_owners(oulad_path / "assessments.csv")
    scores = _read_scores(oulad_path / "studentAssessment.csv", owners, enrollment_keys)
    daily_means = _read_and_aggregate_engagement(
        oulad_path / "studentVle.csv", enrollment_keys,
    )
    return _summarize(enrollments, scores, daily_means)


# ─────────────────────────────────────────────
# Selection and statistics
# ─────────────────────────────────────────────

def _enrollment_key(row: dict[str, str]) -> EnrollmentKey:
    return row["code_module"], row["code_presentation"], row["id_student"]


def _select_enrollments(
    student_info: list[dict[str, str]],
    modules: set[str] | frozenset[str] | None,
    presentations: set[str] | frozenset[str] | None,
) -> list[dict[str, str]]:
    """Keep enrollments matching both filters; ``None`` matches everything."""
    selected = [
        row for row in student_info
        if (modules is None or row["code_module"] in modules)
        and (presentations is None or row["code_presentation"] in presentations)
    ]
    if not selected:
        raise ValueError("No OULAD enrollments selected")
    if modules is not None or presentations is not None:
        logger.info(
            "Filtered to modules %s, presentations %s: %d enrollments",
            sorted_selection(modules), sorted_selection(presentations), len(selected),
        )
    return selected


def sorted_selection(values: set[str] | frozenset[str] | None) -> list[str] | None:
    """Members of a module or presentation filter in sorted order, for messages.

    A set of strings is iterated in an order that changes with the hash seed of
    the process. ``None`` (no filter) stays ``None``.
    """
    return None if values is None else sorted(values, key=repr)


def _summarize(
    enrollments: list[dict[str, str]],
    scores: list[float],
    daily_means: list[float],
) -> OuladTargets:
    """Build the targets from the selected enrollments and their observations."""
    overall_dropout = _fraction(enrollments, "final_result", _WITHDRAWN_RESULT)
    targets = OuladTargets(
        overall_dropout_rate=round(overall_dropout, 4),
        module_dropout_rates=_module_dropout_rates(enrollments),
        **_score_statistics(scores),
        **_engagement_statistics(daily_means),
        disability_rate=round(_fraction(enrollments, "disability", _DISABLED_FLAG), 4),
        gender_male_rate=round(_fraction(enrollments, "gender", _MALE_GENDER), 4),
        n_students=len(enrollments),
    )
    logger.info(
        "OULAD targets: %d enrollments, dropout=%.1f%%, GPA=%.2f, engagement=%.1f clicks/day",
        targets.n_students, overall_dropout * 100, targets.gpa_mean, targets.engagement_mean,
    )
    return targets


def _fraction(enrollments: list[dict[str, str]], column: str, value: str) -> float:
    """Share of enrollments whose column equals the value."""
    return sum(1 for row in enrollments if row[column] == value) / len(enrollments)


def _module_dropout_rates(enrollments: list[dict[str, str]]) -> dict[str, float]:
    """Withdrawn share per code_module, in module order."""
    by_module: dict[str, list[dict[str, str]]] = {}
    for row in enrollments:
        by_module.setdefault(row["code_module"], []).append(row)
    return {
        module: _fraction(rows, "final_result", _WITHDRAWN_RESULT)
        for module, rows in sorted(by_module.items())
    }


def _score_statistics(scores: list[float]) -> dict[str, float]:
    """Score and GPA fields of OuladTargets from per-enrollment mean scores."""
    score_arr = np.array(scores, dtype=float)
    gpa_arr = score_arr / 100.0 * _GPA_SCALE
    return {
        "score_mean": round(float(np.mean(score_arr)), 2),
        "score_std": round(float(np.std(score_arr)), 2),
        "score_median": round(float(np.median(score_arr)), 2),
        "gpa_mean": round(float(np.mean(gpa_arr)), 3),
        "gpa_std": round(float(np.std(gpa_arr)), 3),
    }


def _engagement_statistics(daily_means: list[float]) -> dict[str, float]:
    """Engagement fields of OuladTargets from per-enrollment daily click means."""
    eng_arr = np.array(daily_means, dtype=float)
    mean = float(np.mean(eng_arr))
    std = float(np.std(eng_arr))
    return {
        "engagement_mean": round(mean, 2),
        "engagement_std": round(std, 2),
        "engagement_median": round(float(np.median(eng_arr)), 2),
        "engagement_cv": round(std / mean, 4) if mean > 0 else 0.0,
    }


# ─────────────────────────────────────────────
# CSV readers
# ─────────────────────────────────────────────

@contextmanager
def _open_table(path: Path, required: frozenset[str]) -> Iterator[csv.DictReader]:
    """Open a CSV for row-by-row reading once its header has the required columns."""
    with open(path, encoding=_CSV_ENCODING) as f:
        reader = csv.DictReader(f)
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path.name} missing columns: {sorted(missing)}")
        yield reader


def _read_student_info(path: Path) -> list[dict[str, str]]:
    """Read studentInfo.csv, rejecting repeated enrollments."""
    rows: list[dict[str, str]] = []
    seen: set[EnrollmentKey] = set()
    with _open_table(path, _INFO_COLUMNS) as reader:
        for row in reader:
            key = _enrollment_key(row)
            if key in seen:
                raise ValueError(f"{path.name} duplicate enrollment: {key}")
            seen.add(key)
            rows.append(row)
    return rows


def _read_assessment_owners(path: Path) -> dict[str, AssessmentOwner]:
    """Map each id_assessment in assessments.csv to its module and presentation."""
    if not path.exists():
        raise ValueError(f"OULAD assessment catalog missing: {path}")
    owners: dict[str, AssessmentOwner] = {}
    with _open_table(path, _CATALOG_COLUMNS) as reader:
        for row in reader:
            assessment_id = row["id_assessment"]
            if assessment_id in owners:
                raise ValueError(f"{path.name} duplicate id_assessment: {assessment_id}")
            owners[assessment_id] = (row["code_module"], row["code_presentation"])
    return owners


def _read_scores(
    path: Path,
    owners: dict[str, AssessmentOwner],
    enrollment_keys: set[EnrollmentKey],
) -> list[float]:
    """Read studentAssessment.csv and return the mean numeric score per enrollment.

    Averaging within the enrollment first keeps enrollments with many
    assessments from outweighing those with few.
    """
    enrollment_scores: dict[EnrollmentKey, list[float]] = {}
    with _open_table(path, _SCORE_COLUMNS) as reader:
        for row in reader:
            assessment_id, student_id, raw = row["id_assessment"], row["id_student"], row["score"]
            if assessment_id not in owners:
                raise ValueError(f"{path.name} unknown id_assessment: {assessment_id}")
            module, presentation = owners[assessment_id]
            key = (module, presentation, student_id)
            if key not in enrollment_keys:
                continue
            try:
                score = float(raw)
            except ValueError:
                continue
            if not math.isfinite(score):
                raise ValueError(
                    f"{path.name} non-finite score for assessment {assessment_id}, "
                    f"student {student_id}: {raw}"
                )
            enrollment_scores.setdefault(key, []).append(score)

    if not enrollment_scores:
        raise ValueError("No assessed OULAD enrollments")
    return [sum(values) / len(values) for values in enrollment_scores.values()]


def _read_and_aggregate_engagement(
    path: Path,
    enrollment_keys: set[EnrollmentKey],
) -> list[float]:
    """Stream studentVle.csv and return the mean daily clicks per enrollment.

    Only days with rows count; missing days are not treated as zero clicks.
    Aggregates on-the-fly to avoid loading 10M+ rows into memory.
    """
    enrollment_days: dict[EnrollmentKey, dict[str, int]] = {}
    with _open_table(path, _VLE_COLUMNS) as reader:
        for row in reader:
            key = _enrollment_key(row)
            if key not in enrollment_keys:
                continue
            try:
                clicks = int(row["sum_click"])
            except ValueError:
                continue
            days = enrollment_days.setdefault(key, {})
            days[row["date"]] = days.get(row["date"], 0) + clicks

    if not enrollment_days:
        raise ValueError("No observed OULAD engagement")
    return [sum(days.values()) / len(days) for days in enrollment_days.values()]

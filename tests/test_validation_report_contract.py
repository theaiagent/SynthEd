"""Coverage and legacy compatibility for the shared validation report contract."""

import pytest

from synthed.validation import report_contract
from synthed.validation.report_contract import (
    result_status, summarize_results, validation_summary,
)


def test_summary_excludes_unassessed_rows_from_pass_rate():
    """One unassessed row must change coverage without changing assessed quality."""
    summary = summarize_results([
        {"passed": True}, {"passed": False},
        {"passed": False, "status": "not_assessed", "details": "constant input"},
    ])
    assert summary == {"total_tests": 3, "assessed_tests": 2, "passed": 1,
                       "failed": 1, "not_assessed": 1, "pass_rate": 0.5,
                       "by_level": [], "assessment_complete": False}


def test_no_letter_grade_is_computed():
    """The summary states counts; it has no letter and no helper that makes one."""
    assert not hasattr(report_contract, "quality_grade")
    for rows in ([], [{"passed": True}] * 20, [{"passed": False}] * 20):
        assert "overall_quality" not in summarize_results(rows)


def test_unassessed_rows_are_coverage_not_failure():
    assert summarize_results([])["assessment_complete"] is True
    assert summarize_results([{"status": "not_assessed", "passed": False}])["assessment_complete"] is False


def test_modern_results_override_stale_summary():
    """Coverage must be derived from actual rows when they are available."""
    summary = validation_summary({"summary": {"passed": 20}, "results": [
        {"passed": True}, {"passed": False, "status": "not_assessed"},
    ]})
    assert summary["passed"] == 1
    assert summary["assessed_tests"] == 1
    assert summary["not_assessed"] == 1


def test_summary_only_legacy_report_keeps_its_counts_and_drops_its_letter():
    """Historical summaries must not acquire guessed missing assessments."""
    original = {"total_tests": 4, "passed": 3, "failed": 1,
                "pass_rate": 0.75, "overall_quality": "B (Good)"}
    report = {"summary": original}
    summary = validation_summary(report)
    assert summary["assessed_tests"] == 4
    assert summary["not_assessed"] == 0
    assert (summary["passed"], summary["failed"], summary["total_tests"]) == (3, 1, 4)
    assert summary["by_level"] == []
    assert "overall_quality" not in summary
    assert original == report["summary"]
    assert original["overall_quality"] == "B (Good)"


def test_counts_per_level_follow_the_rows():
    rows = [
        {"level": 1, "passed": True}, {"level": 1, "passed": False},
        {"level": 2, "passed": True},
        {"level": 5, "passed": False, "status": "not_assessed", "details": "no backstories"},
    ]
    summary = summarize_results(rows)
    assert summary["by_level"] == [
        {"level": 1, "name": "Marginal distributions", "total_tests": 2, "assessed_tests": 2,
         "passed": 1, "failed": 1, "not_assessed": 0},
        {"level": 2, "name": "Correlation structure", "total_tests": 1, "assessed_tests": 1,
         "passed": 1, "failed": 0, "not_assessed": 0},
        {"level": 5, "name": "Backstory", "total_tests": 1, "assessed_tests": 0,
         "passed": 0, "failed": 0, "not_assessed": 1},
    ]
    for key in ("total_tests", "assessed_tests", "passed", "failed", "not_assessed"):
        assert sum(level[key] for level in summary["by_level"]) == summary[key]


def test_rows_without_a_level_are_in_the_totals_only():
    summary = summarize_results([{"passed": True}, {"level": 3, "passed": False}])
    assert summary["total_tests"] == 2
    assert [level["level"] for level in summary["by_level"]] == [3]


@pytest.mark.parametrize("level", [0, 6, "1", 1.0, True])
def test_unknown_level_is_rejected(level):
    with pytest.raises(ValueError, match="Unknown validation level"):
        summarize_results([{"level": level, "passed": True}])


@pytest.mark.parametrize("row", [{"status": "other"}, {"status": "passed", "passed": False},
                                 {"status": "not_assessed", "passed": True}])
def test_invalid_row_status_cannot_be_silently_classified(row):
    """Inconsistent external rows must fail before a score is displayed."""
    with pytest.raises(ValueError):
        result_status(row)


@pytest.mark.parametrize("rows", [
    [],
    [{"test": "a", "status": "not_assessed", "passed": False},
     {"test": "b", "status": "not_assessed", "passed": False}],
])
def test_share_of_no_assessed_check_is_undefined(rows):
    """Nothing was assessed, so nothing failed: the share is absent, not 0.0."""
    summary = summarize_results(rows)
    assert summary["assessed_tests"] == 0
    assert summary["pass_rate"] is None
    assert validation_summary({"results": rows})["pass_rate"] is None


def test_summary_without_rows_or_counts_has_no_share():
    assert validation_summary({})["pass_rate"] is None

"""Grade, outcome and reason of every student x course x semester enrollment."""

from __future__ import annotations

import csv
import logging

import pytest

from synthed.agents.factory import StudentFactory
from synthed.data_output.exporter import DataExporter
from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.course_grading import assign_course_outcomes, coursework_total
from synthed.simulation.engine import SimulationEngine
from synthed.simulation.environment import ODLEnvironment
from synthed.simulation.grading import GradingConfig
from synthed.simulation.state import CourseAssessmentRecord, CourseOutcome, SimulationState
from synthed.simulation.statistics import course_outcome_summary

_SEEDS = (42, 7, 123)
_POLICIES = ("zero", "redistribute")


def _record(midterm=0.8, assignments=(0.6, 0.4), due=2, forum=(0.5, 0.7), **overrides):
    values = {
        "midterm_expected": True, "midterm_score": midterm, "assignments_due": due,
        "assignment_scores": list(assignments), "has_forum": True, "forum_scores": list(forum),
    }
    return CourseAssessmentRecord(**{**values, **overrides})


def _state(records, finals, sid="s1", *, offered=None, dropped=False):
    return SimulationState(
        sid, has_dropped_out=dropped, courses_enrolled=tuple(records),
        final_courses_expected=tuple(records) if offered is None else tuple(offered),
        final_scores_by_course=dict(finals), course_records=dict(records),
    )


def _grade(*states, **config):
    by_id = {state.student_id: state for state in states}
    assign_course_outcomes(by_id, GradingConfig(**config))
    return [state.course_outcomes for state in states]


class TestCoursework:
    def test_components_are_weighted(self):
        # 0.5 * 0.8 + 0.3 * (0.6 + 0.4) / 2 + 0.2 * (0.5 + 0.7) / 2
        assert coursework_total(_record(), GradingConfig()) == pytest.approx(0.67)

    @pytest.mark.parametrize("policy", _POLICIES)
    def test_missed_assignment_counts_over_the_slots_due(self, policy):
        # 0.4 + 0.3 * 0.6 / 3 + 0.12
        record = _record(assignments=(0.6,), due=3)
        assert coursework_total(record, GradingConfig(missing_policy=policy)) == pytest.approx(0.58)

    @pytest.mark.parametrize("policy", _POLICIES)
    @pytest.mark.parametrize(("absent", "expected"), [
        # Each expected value is the rest of the weighted sum over its weight.
        ({"has_forum": False, "forum_scores": []}, (0.4 + 0.15) / 0.8),
        ({"assignments_due": 0, "assignment_scores": []}, (0.4 + 0.12) / 0.7),
        ({"midterm_expected": False, "midterm_score": None}, (0.15 + 0.12) / 0.5),
    ], ids=["forum", "assignments", "midterm"])
    def test_component_not_offered_is_skipped_under_both_policies(self, policy, absent, expected):
        record = _record(**absent)
        assert coursework_total(record, GradingConfig(missing_policy=policy)) == pytest.approx(expected)

    @pytest.mark.parametrize(("missed", "zero", "redistribute"), [
        ({"forum_scores": []}, 0.55, 0.55 / 0.8),
        ({"assignment_scores": []}, 0.52, 0.52 / 0.7),
        ({"midterm_score": None}, 0.27, 0.27 / 0.5),
    ], ids=["forum", "assignments", "midterm"])
    def test_missed_component_follows_the_policy(self, missed, zero, redistribute):
        record = _record(**missed)
        assert coursework_total(record, GradingConfig()) == pytest.approx(zero)
        cfg = GradingConfig(missing_policy="redistribute")
        assert coursework_total(record, cfg) == pytest.approx(redistribute)

    def test_no_component_left_is_none(self):
        assert coursework_total(CourseAssessmentRecord(), GradingConfig()) is None
        assert coursework_total(_record(), GradingConfig(midterm_components={})) is None


class TestOneEnrollment:
    def test_grade_uses_the_scores_of_its_own_course(self):
        records = {"A": _record(), "B": _record(midterm=0.0, assignments=(0.0, 0.0), forum=(0.0,))}
        [outcomes] = _grade(_state(records, {"A": 0.9, "B": 0.1}))

        assert outcomes["A"].grade == pytest.approx(0.4 * 0.67 + 0.6 * 0.9)
        assert outcomes["B"].grade == pytest.approx(0.06)
        assert (outcomes["A"].outcome, outcomes["A"].reason) == ("Distinction", None)
        assert (outcomes["B"].outcome, outcomes["B"].reason) == ("Fail", "below_pass_threshold")

    def test_floor_is_applied_to_the_stored_raw_grade_only_for_the_thresholds(self):
        # 0.45 + 0.55 * 0.4 = 0.67: a pass, although the raw grade is below 0.64.
        record = _record(midterm=0.4, assignments=(0.4, 0.4), forum=(0.4,))
        [outcomes] = _grade(_state({"A": record}, {"A": 0.4}))
        assert outcomes["A"].grade == pytest.approx(0.4)
        assert outcomes["A"].outcome == "Pass"

    @pytest.mark.parametrize("policy", _POLICIES)
    @pytest.mark.parametrize("mode", ["mixed", "exam_only"])
    def test_missed_final_fails_that_course_only(self, mode, policy):
        records = {"A": _record(), "B": _record()}
        [outcomes] = _grade(
            _state(records, {"A": 0.9}), assessment_mode=mode, missing_policy=policy,
        )
        assert outcomes["A"].outcome == "Distinction"
        assert outcomes["B"] == CourseOutcome(
            coursework=outcomes["A"].coursework, outcome="Fail", reason="final_not_sat",
        )

    @pytest.mark.parametrize("mode", ["mixed", "exam_only"])
    def test_final_that_was_not_offered_leaves_no_outcome(self, mode):
        [outcomes] = _grade(_state({"A": _record()}, {}, offered=()), assessment_mode=mode)
        assert outcomes["A"].outcome is None
        assert outcomes["A"].grade is None
        assert outcomes["A"].reason == "final_not_offered"

    def test_continuous_mode_needs_no_final(self):
        [outcomes] = _grade(_state({"A": _record()}, {}, offered=()), assessment_mode="continuous")
        assert outcomes["A"].grade == pytest.approx(0.67)
        assert outcomes["A"].outcome == "Distinction"

    @pytest.mark.parametrize("mode", ["mixed", "continuous"])
    def test_course_without_coursework_fails(self, mode):
        [outcomes] = _grade(
            _state({"A": CourseAssessmentRecord()}, {"A": 0.9}), assessment_mode=mode,
        )
        assert outcomes["A"] == CourseOutcome(outcome="Fail", reason="no_coursework")

    def test_exam_only_ignores_missing_coursework(self):
        [outcomes] = _grade(
            _state({"A": CourseAssessmentRecord()}, {"A": 0.9}), assessment_mode="exam_only",
        )
        assert outcomes["A"] == CourseOutcome(grade=0.9, outcome="Distinction")

    def test_dropout_withdraws_every_course_and_grades_none(self):
        state = _state({"A": _record(), "B": _record()}, {"A": 0.9}, dropped=True)
        [outcomes] = _grade(state)
        assert set(outcomes.values()) == {CourseOutcome(outcome="Withdrawn", reason="withdrawn")}

    def test_state_without_expected_finals_is_an_error(self):
        state = _state({"A": _record()}, {})
        state.final_courses_expected = None
        with pytest.raises(ValueError, match="expected-final provenance"):
            _grade(state)

    def test_student_level_fields_are_not_touched(self):
        state = _state({"A": _record()}, {"A": 0.9})
        state.outcome, state.semester_grade, state.final_score = "Fail", 0.1, 0.2
        _grade(state)
        assert (state.outcome, state.semester_grade, state.final_score) == ("Fail", 0.1, 0.2)


class TestRequirements:
    @pytest.mark.parametrize(("offered", "outcome", "reason"), [
        ((), None, "final_not_offered"), (("A",), "Fail", "hurdle_not_met"),
    ], ids=["not-offered", "not-sat"])
    def test_final_hurdle_in_continuous_mode(self, offered, outcome, reason):
        """The hurdle cannot be judged when the course never offered its final."""
        [outcomes] = _grade(
            _state({"A": _record()}, {}, offered=offered), assessment_mode="continuous",
            dual_hurdle=True, component_pass_thresholds={"final": 0.6},
        )
        assert (outcomes["A"].outcome, outcomes["A"].reason) == (outcome, reason)

    def test_eligibility_is_checked_per_course(self):
        records = {"A": _record(), "B": _record(midterm=0.1, assignments=(0.1,), forum=(0.1,))}
        [outcomes] = _grade(
            _state(records, {"A": 0.9, "B": 0.9}), exam_eligibility_threshold=0.6,
        )
        assert outcomes["A"].outcome == "Distinction"
        assert (outcomes["B"].grade, outcomes["B"].reason) == (None, "not_eligible")
        assert outcomes["B"].outcome == "Fail"

    @pytest.mark.parametrize(("component", "low"), [
        ("midterm", {"midterm": 0.1, "assignments": (0.1,), "forum": (0.1,)}),
        ("final", {}),
    ])
    def test_hurdle_is_checked_per_course(self, component, low):
        records = {"A": _record(), "B": _record(**low)}
        finals = {"A": 0.95, "B": 0.95 if low else 0.1}
        [outcomes] = _grade(
            _state(records, finals), dual_hurdle=True, component_pass_thresholds={component: 0.6},
        )
        assert outcomes["A"].outcome == "Distinction"
        assert (outcomes["B"].outcome, outcomes["B"].reason) == ("Fail", "hurdle_not_met")
        assert outcomes["B"].grade is not None

    @pytest.mark.parametrize("policy", _POLICIES)
    def test_floor_does_not_stand_in_for_missing_evidence(self, policy):
        missed = _record(midterm=None, assignments=(), forum=())
        [outcomes] = _grade(
            _state({"A": missed}, {"A": 0.9}), assessment_mode="exam_only",
            missing_policy=policy, exam_eligibility_threshold=0.0,
        )
        assert outcomes["A"].reason == "not_eligible"

    def test_first_applicable_reason_is_stored(self):
        """Each step removes the reason above it; the rest stay in force."""
        weak = _record(midterm=0.0, assignments=(0.0,), forum=(0.0,))
        config = {
            "exam_eligibility_threshold": 0.6, "dual_hurdle": True,
            "component_pass_thresholds": {"final": 0.6},
        }

        def reason(record, finals, *, offered=("A",), dropped=False, **changes):
            [outcomes] = _grade(
                _state({"A": record}, finals, offered=offered, dropped=dropped),
                **{**config, **changes},
            )
            return outcomes["A"].reason

        empty = CourseAssessmentRecord()
        assert reason(empty, {}, offered=(), dropped=True) == "withdrawn"
        assert reason(empty, {}, offered=()) == "final_not_offered"
        assert reason(empty, {}) == "final_not_sat"
        assert reason(empty, {"A": 0.0}) == "no_coursework"
        assert reason(weak, {"A": 0.0}) == "not_eligible"
        assert reason(weak, {"A": 0.0}, exam_eligibility_threshold=None) == "hurdle_not_met"
        assert reason(
            weak, {"A": 0.0}, exam_eligibility_threshold=None, dual_hurdle=False,
        ) == "below_pass_threshold"


class TestRelativeCohorts:
    _CONFIG = {
        "assessment_mode": "exam_only", "grading_method": "relative",
        "relative_cutoff_table": ((0, 50, 62),),
    }

    def _cohort(self, finals_by_course):
        """One student per position; every student takes every course."""
        size = len(next(iter(finals_by_course.values())))
        return [
            _state(
                {cid: _record() for cid in finals_by_course},
                {cid: finals[i] for cid, finals in finals_by_course.items()}, sid=f"s{i}",
            )
            for i in range(size)
        ]

    def test_each_course_is_its_own_cohort(self):
        # The same spread at two levels: pooled, all of "LOW" would fail and
        # all of "HIGH" would pass. T-scores per course: 37.8, 50 and 62.2.
        results = _grade(*self._cohort({"LOW": (0.1, 0.2, 0.3), "HIGH": (0.7, 0.8, 0.9)}),
                         **self._CONFIG)
        for course_id in ("LOW", "HIGH"):
            assert results[0][course_id].outcome == "Fail"
            assert results[2][course_id].outcome == "Distinction"

    def test_unmet_hurdle_stays_in_the_cohort(self):
        # With the 0.0 final the mean is 0.4 and 0.6 is above it; without it
        # 0.6 would be the lower of two grades and fail.
        results = _grade(
            *self._cohort({"A": (0.0, 0.6, 0.7)}), **self._CONFIG,
            grade_floor=0.0, dual_hurdle=True, component_pass_thresholds={"final": 0.2},
        )
        assert results[0]["A"].reason == "hurdle_not_met"
        assert results[1]["A"].outcome == "Pass"

    def test_enrollments_without_a_grade_are_outside_the_cohort(self):
        students = self._cohort({"A": (0.0, 0.6, 0.7)})
        students[0].has_dropped_out = True
        results = _grade(*students, **self._CONFIG)
        assert [r["A"].outcome for r in results] == ["Withdrawn", "Fail", "Pass"]

    @pytest.mark.parametrize("finals", [(0.9,), (0.9, 0.9, 0.9)], ids=["single", "no-spread"])
    def test_cohort_without_spread_is_graded_absolutely(self, finals, caplog):
        with caplog.at_level(logging.WARNING):
            results = _grade(*self._cohort({"A": finals}), **self._CONFIG)
        # 0.945 after the floor, not the t-score of 50.
        assert {r["A"].outcome for r in results} == {"Distinction"}
        assert "course 'A'" in caplog.text
        assert "falling back to absolute" in caplog.text

    def test_small_cohort_is_reported_by_course(self, caplog):
        with caplog.at_level(logging.WARNING):
            _grade(*self._cohort({"A": (0.1, 0.2, 0.3)}), **self._CONFIG)
        assert "n=3 < 30 (course 'A')" in caplog.text


class TestSummary:
    def _semesters(self):
        first = {
            "s1": SimulationState("s1", course_outcomes={
                "A": CourseOutcome(outcome="Pass"),
                "B": CourseOutcome(outcome="Fail", reason="final_not_sat"),
                "C": CourseOutcome(reason="final_not_offered"),
            }),
            "s2": SimulationState("s2", course_outcomes={
                "A": CourseOutcome(outcome="Withdrawn", reason="withdrawn"),
            }),
        }
        second = {"s1": SimulationState("s1", course_outcomes={
            "A": CourseOutcome(outcome="Distinction"),
        })}
        return [first, second]

    def test_rates_count_enrollments_of_every_semester(self):
        summary = course_outcome_summary(self._semesters())
        total = summary["total"]
        assert total["enrollments"] == 4
        assert total["enrollments_without_outcome"] == 1
        assert {k: total[k] for k in total if k.endswith("_rate")} == {
            "distinction_rate": 0.25, "pass_rate": 0.25, "fail_rate": 0.25, "withdrawn_rate": 0.25,
        }
        assert total["reason_distribution"] == {
            "final_not_offered": 1, "final_not_sat": 1, "withdrawn": 1,
        }
        first, second = summary["by_semester"]
        assert (first["semester"], first["enrollments"]) == (1, 3)
        assert first["fail_rate"] == pytest.approx(1 / 3)
        assert (second["semester"], second["distinction_rate"]) == (2, 1.0)

    def test_rates_are_none_without_any_outcome(self):
        state = SimulationState("s1", course_outcomes={"A": CourseOutcome(reason="final_not_offered")})
        total = course_outcome_summary([{"s1": state}])["total"]
        assert total["enrollments"] == 0
        assert total["pass_rate"] is None


def _rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class TestExport:
    def test_row_holds_the_evidence_and_the_result(self, tmp_path):
        student = StudentFactory(seed=42).generate_population(n=1)[0]
        records = {
            "A": _record(assignments=(0.6,), due=3, forum=()),
            "B": CourseAssessmentRecord(),
        }
        state = _state(records, {"A": 0.0}, sid=student.id, offered=("A",))
        _grade(state)

        path = DataExporter(str(tmp_path)).export_course_outcomes([student], [{student.id: state}])

        first, second = _rows(path)
        assert float(first.pop("coursework_score")) == pytest.approx(0.46)
        assert float(first.pop("course_grade")) == pytest.approx(0.4 * 0.46)
        assert float(first.pop("assignment_score")) == pytest.approx(0.2)
        assert first == {
            "student_id": student.id, "display_id": student.display_id, "semester": "1",
            "course_id": "A", "midterm_offered": "1", "midterm_score": "0.8",
            "assignments_due": "3", "assignments_submitted": "1",
            "forum_offered": "1", "forum_posts": "0", "forum_score": "",
            "final_offered": "1", "final_score": "0.0",
            "outcome": "Fail", "reason": "below_pass_threshold",
        }
        assert {k for k, v in second.items() if v == ""} == {
            "midterm_score", "assignment_score", "forum_score", "coursework_score",
            "final_score", "course_grade", "outcome",
        }
        assert second["reason"] == "final_not_offered"


class TestSeededRuns:
    @pytest.mark.parametrize("seed", _SEEDS)
    def test_default_run_is_complete_and_consistent(self, tmp_path, seed):
        report = SynthEdPipeline(config=PipelineConfig(
            seed=seed, output_dir=str(tmp_path),
        )).run(n_students=60)

        rows = _rows(report["exported_files"]["course_outcomes"])
        assert len({(r["student_id"], r["course_id"], r["semester"]) for r in rows}) == len(rows)
        assert not {r["reason"] for r in rows} & {"final_not_offered", "no_coursework"}
        for row in rows:
            assert row["outcome"]
            assert (row["reason"] == "") == (row["outcome"] in ("Pass", "Distinction"))
            if row["reason"] == "final_not_sat":
                assert row["final_score"] == ""
            assert (row["course_grade"] != "") == (
                row["final_score"] != "" and row["outcome"] != "Withdrawn"
            )
        total = report["simulation_summary"]["course_outcomes"]["total"]
        assert total["enrollments"] == len(rows)
        assert total["outcome_distribution"] == {
            label: sum(r["outcome"] == label for r in rows)
            for label in ("Distinction", "Pass", "Fail", "Withdrawn")
        }

    @pytest.mark.parametrize("seed", _SEEDS)
    def test_every_semester_is_exported(self, tmp_path, seed):
        report = SynthEdPipeline(config=PipelineConfig(
            seed=seed, output_dir=str(tmp_path), n_semesters=2,
        )).run(n_students=60)

        rows = _rows(report["exported_files"]["course_outcomes"])
        summary = report["simulation_summary"]["course_outcomes"]
        assert [s["semester"] for s in summary["by_semester"]] == [1, 2]
        for semester in summary["by_semester"]:
            exported = [r for r in rows if r["semester"] == str(semester["semester"])]
            assert exported
            assert len(exported) == semester["enrollments"]
        assert len(rows) == summary["total"]["enrollments"]

    @pytest.mark.parametrize("seed", _SEEDS)
    def test_run_that_ends_before_the_finals_has_no_course_outcome(self, seed):
        students = StudentFactory(seed=seed).generate_population(n=30)
        env = ODLEnvironment(total_weeks=7)
        _, states, _ = SimulationEngine(env, seed=seed).run(students)
        reasons = {
            result.reason for state in states.values() if not state.has_dropped_out
            for result in state.course_outcomes.values()
        }
        assert reasons == {"final_not_offered"}

    def test_course_outcomes_cannot_be_passed_as_a_starting_override(self):
        [student] = StudentFactory(seed=42).generate_population(n=1)
        with pytest.raises(ValueError, match="course_outcomes"):
            SimulationEngine(ODLEnvironment(), seed=42).run(
                [student], initial_state_overrides={student.id: {"course_outcomes": {}}},
            )

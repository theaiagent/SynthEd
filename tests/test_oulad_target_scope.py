"""OULAD target extraction is scoped to selected module/presentation enrollments."""

import codecs
import csv
import logging
import re

import pytest

from synthed.analysis.oulad_targets import extract_targets
from synthed.analysis.oulad_validator import VALIDATION_MODULES, validate_against_oulad

INFO_COLUMNS = (
    "code_module", "code_presentation", "id_student", "gender", "disability", "final_result",
)
ASSESSMENT_COLUMNS = ("id_assessment", "code_module", "code_presentation")
SCORE_COLUMNS = ("id_assessment", "id_student", "score")
VLE_COLUMNS = ("code_module", "code_presentation", "id_student", "date", "sum_click")

EMPTY_SELECTION = "No OULAD enrollments selected"


def _base_tables(aaa_scores=(10, 20), aaa_clicks=(2, 4), ccc_score=90, ccc_clicks=100):
    """Student 1 takes AAA and CCC, student 2 takes AAA only."""
    return {
        "studentInfo": (INFO_COLUMNS, [
            ("AAA", "2026J", 1, "M", "N", "Pass"),
            ("AAA", "2026J", 2, "F", "N", "Pass"),
            ("CCC", "2026J", 1, "M", "N", "Pass"),
        ]),
        "assessments": (ASSESSMENT_COLUMNS, [
            (11, "AAA", "2026J"),
            (22, "CCC", "2026J"),
        ]),
        "studentAssessment": (SCORE_COLUMNS, [
            (11, 1, aaa_scores[0]),
            (11, 2, aaa_scores[1]),
            (22, 1, ccc_score),
        ]),
        "studentVle": (VLE_COLUMNS, [
            ("AAA", "2026J", 1, 0, aaa_clicks[0]),
            ("AAA", "2026J", 2, 0, aaa_clicks[1]),
            ("CCC", "2026J", 1, 0, ccc_clicks),
        ]),
    }


def _with_rows(tables, name, rows):
    """Copy of the tables with one table's rows replaced."""
    header, _ = tables[name]
    return {**tables, name: (header, rows)}


def _with_extra_rows(tables, name, *rows):
    """Copy of the tables with rows appended to one table."""
    return _with_rows(tables, name, [*tables[name][1], *rows])


def _with_second_presentation(tables):
    """Student 1 repeats AAA in 2026B with score 80 and 8 clicks."""
    tables = _with_extra_rows(tables, "studentInfo", ("AAA", "2026B", 1, "M", "N", "Pass"))
    tables = _with_extra_rows(tables, "assessments", (33, "AAA", "2026B"))
    tables = _with_extra_rows(tables, "studentAssessment", (33, 1, 80))
    return _with_extra_rows(tables, "studentVle", ("AAA", "2026B", 1, 0, 8))


def _write_tables(directory, tables):
    directory.mkdir(exist_ok=True)
    for name, (header, rows) in tables.items():
        with (directory / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            writer.writerows(rows)
    return directory


def test_scope_and_catalog_join(tmp_path):
    _write_tables(tmp_path, _base_tables())

    aaa = extract_targets(tmp_path, {"AAA"})
    ccc = extract_targets(tmp_path, {"CCC"})

    assert (aaa.n_students, aaa.score_mean, aaa.gpa_mean) == (2, 15.0, 0.6)
    assert (aaa.engagement_mean, aaa.engagement_cv) == (3.0, 0.3333)
    assert (ccc.score_mean, ccc.engagement_mean) == (90.0, 100.0)
    with pytest.raises(ValueError, match=EMPTY_SELECTION):
        extract_targets(tmp_path, set())


class TestSelection:
    @pytest.mark.parametrize("selected, changed", [
        ("AAA", {"ccc_score": 900, "ccc_clicks": 1000}),
        ("CCC", {"aaa_scores": (55, 65), "aaa_clicks": (700, 800)}),
    ])
    def test_other_module_values_do_not_change_targets(self, tmp_path, selected, changed):
        baseline = _write_tables(tmp_path / "baseline", _base_tables())
        modified = _write_tables(tmp_path / "modified", _base_tables(**changed))

        assert extract_targets(modified, {selected}) == extract_targets(baseline, {selected})

    def test_presentation_filter_separates_repeat_enrollments(self, tmp_path):
        baseline = _write_tables(tmp_path / "baseline", _base_tables())
        repeated = _write_tables(
            tmp_path / "repeated", _with_second_presentation(_base_tables()),
        )

        scoped = extract_targets(repeated, {"AAA"}, presentations={"2026J"})

        assert scoped == extract_targets(baseline, {"AAA"})
        assert extract_targets(repeated, {"AAA"}).n_students == 3

    @pytest.mark.parametrize("modules, presentations", [
        (set(), None),
        (None, set()),
        ({"ZZZ"}, None),
        (None, {"1999A"}),
    ])
    def test_empty_selection_raises(self, tmp_path, modules, presentations):
        _write_tables(tmp_path, _base_tables())

        with pytest.raises(ValueError, match=EMPTY_SELECTION):
            extract_targets(tmp_path, modules, presentations=presentations)

    def test_header_only_student_info_raises(self, tmp_path):
        _write_tables(tmp_path, _with_rows(_base_tables(), "studentInfo", []))

        with pytest.raises(ValueError, match=EMPTY_SELECTION):
            extract_targets(tmp_path)

    def test_empty_selection_is_reported_before_other_files_are_opened(self, tmp_path):
        _write_tables(tmp_path, {"studentInfo": _base_tables()["studentInfo"]})

        with pytest.raises(ValueError, match=EMPTY_SELECTION):
            extract_targets(tmp_path, set())


class TestObservationUnit:
    def test_each_enrollment_is_one_score_observation(self, tmp_path):
        tables = _with_extra_rows(_base_tables(), "assessments", (12, "AAA", "2026J"))
        tables = _with_rows(tables, "studentAssessment", [(11, 1, 0), (12, 1, 100), (11, 2, 0)])
        _write_tables(tmp_path, tables)

        assert extract_targets(tmp_path, {"AAA"}).score_mean == 25.0

    def test_engagement_averages_observed_days_per_enrollment(self, tmp_path):
        # Student 1: day 0 = 2 + 4, day 5 = 10 -> mean 8. Student 2: day 0 = 2.
        _write_tables(tmp_path, _with_rows(_base_tables(), "studentVle", [
            ("AAA", "2026J", 1, 0, 2),
            ("AAA", "2026J", 1, 0, 4),
            ("AAA", "2026J", 1, 5, 10),
            ("AAA", "2026J", 2, 0, 2),
        ]))

        targets = extract_targets(tmp_path, {"AAA"})

        assert targets.engagement_mean == 5.0
        assert targets.engagement_median == 5.0
        assert targets.engagement_std == 3.0

    def test_non_integer_clicks_add_no_observed_day(self, tmp_path):
        _write_tables(tmp_path, _with_extra_rows(
            _base_tables(), "studentVle",
            ("AAA", "2026J", 1, 5, ""), ("AAA", "2026J", 1, 6, "abc"),
        ))

        assert extract_targets(tmp_path, {"AAA"}).engagement_mean == 3.0

    def test_score_median_is_the_middle_enrollment(self, tmp_path):
        tables = _with_extra_rows(
            _base_tables(aaa_scores=(0, 0)), "studentInfo",
            ("AAA", "2026J", 3, "F", "N", "Pass"),
        )
        _write_tables(tmp_path, _with_extra_rows(tables, "studentAssessment", (11, 3, 90)))

        targets = extract_targets(tmp_path, {"AAA"})

        assert (targets.score_mean, targets.score_median) == (30.0, 0.0)

    def test_rates_count_selected_enrollments(self, tmp_path):
        _write_tables(tmp_path, _with_rows(_base_tables(), "studentInfo", [
            ("AAA", "2026J", 1, "M", "Y", "Withdrawn"),
            ("AAA", "2026J", 2, "M", "N", "Pass"),
            ("AAA", "2026J", 3, "M", "N", "Fail"),
            ("AAA", "2026J", 4, "F", "N", "Pass"),
            ("CCC", "2026J", 1, "M", "Y", "Withdrawn"),
            ("CCC", "2026J", 5, "F", "Y", "Withdrawn"),
        ]))

        targets = extract_targets(tmp_path, {"AAA"})

        assert targets.n_students == 4
        assert targets.overall_dropout_rate == 0.25
        assert targets.module_dropout_rates == {"AAA": 0.25}
        assert targets.disability_rate == 0.25
        assert targets.gender_male_rate == 0.75


class TestMissingObservations:
    def test_selection_without_numeric_scores_raises(self, tmp_path):
        _write_tables(tmp_path, _base_tables(aaa_scores=("", "abc")))

        with pytest.raises(ValueError, match="No assessed OULAD enrollments"):
            extract_targets(tmp_path, {"AAA"})

    def test_selection_without_engagement_raises(self, tmp_path):
        _write_tables(tmp_path, _with_rows(
            _base_tables(), "studentVle", [("CCC", "2026J", 1, 0, 100)],
        ))

        with pytest.raises(ValueError, match="No observed OULAD engagement"):
            extract_targets(tmp_path, {"AAA"})

    @pytest.mark.parametrize("raw", ["", "abc"])
    def test_non_numeric_score_is_skipped(self, tmp_path, raw):
        _write_tables(tmp_path, _base_tables(aaa_scores=(raw, 20)))

        targets = extract_targets(tmp_path, {"AAA"})

        assert (targets.score_mean, targets.n_students) == (20.0, 2)


class TestEncoding:
    def test_byte_order_mark_is_accepted_in_every_table(self, tmp_path):
        plain = extract_targets(_write_tables(tmp_path / "plain", _base_tables()), {"AAA"})
        marked = _write_tables(tmp_path / "marked", _base_tables())
        for table in marked.glob("*.csv"):
            table.write_bytes(codecs.BOM_UTF8 + table.read_bytes())

        assert extract_targets(marked, {"AAA"}) == plain


class TestInvalidTables:
    def test_missing_catalog_file_raises(self, tmp_path):
        tables = {k: v for k, v in _base_tables().items() if k != "assessments"}
        _write_tables(tmp_path, tables)

        with pytest.raises(
            ValueError, match=r"OULAD assessment catalog missing: .*assessments\.csv",
        ):
            extract_targets(tmp_path)

    def test_duplicate_catalog_id_raises(self, tmp_path):
        _write_tables(tmp_path, _with_extra_rows(
            _base_tables(), "assessments", (11, "CCC", "2026J"),
        ))

        with pytest.raises(ValueError, match=r"assessments\.csv duplicate id_assessment: 11"):
            extract_targets(tmp_path)

    @pytest.mark.parametrize("student", [1, 99])
    def test_score_without_catalog_entry_raises(self, tmp_path, student):
        _write_tables(tmp_path, _with_extra_rows(
            _base_tables(), "studentAssessment", (77, student, 50),
        ))

        with pytest.raises(ValueError, match=r"studentAssessment\.csv unknown id_assessment: 77"):
            extract_targets(tmp_path, {"AAA"})

    def test_duplicate_enrollment_raises_even_outside_the_selection(self, tmp_path):
        _write_tables(tmp_path, _with_extra_rows(
            _base_tables(), "studentInfo", ("CCC", "2026J", 1, "M", "N", "Fail"),
        ))
        message = "studentInfo.csv duplicate enrollment: ('CCC', '2026J', '1')"

        with pytest.raises(ValueError, match=re.escape(message)):
            extract_targets(tmp_path, {"AAA"})

    @pytest.mark.parametrize("name, column", [
        ("studentInfo", "id_student"),
        ("assessments", "code_presentation"),
        ("studentAssessment", "id_assessment"),
        ("studentVle", "code_module"),
    ])
    def test_missing_column_raises(self, tmp_path, name, column):
        tables = _base_tables()
        header, rows = tables[name]
        dropped = header.index(column)
        reduced = [row[:dropped] + row[dropped + 1:] for row in (header, *rows)]
        _write_tables(tmp_path, {**tables, name: (reduced[0], reduced[1:])})
        message = f"{name}.csv missing columns: ['{column}']"

        with pytest.raises(ValueError, match=re.escape(message)):
            extract_targets(tmp_path)

    @pytest.mark.parametrize("raw", ["nan", "inf", "-inf"])
    def test_non_finite_score_raises(self, tmp_path, raw):
        _write_tables(tmp_path, _base_tables(aaa_scores=(raw, 20)))
        message = (
            f"studentAssessment.csv non-finite score for assessment 11, student 1: {raw}"
        )

        with pytest.raises(ValueError, match=re.escape(message)):
            extract_targets(tmp_path, {"AAA"})


class TestValidatorForwarding:
    @pytest.fixture
    def simulation_calls(self, monkeypatch):
        """Replace the costly simulation with fixed metrics and record its calls."""
        calls = []

        def fixed_simulation(*args, **kwargs):
            calls.append((args, kwargs))
            return {
                "dropout_rate": 0.3,
                "mean_gpa": 2.0,
                "mean_engagement": 0.5,
                "std_engagement": 0.1,
            }

        monkeypatch.setattr(
            "synthed.analysis.oulad_validator.run_simulation_with_overrides", fixed_simulation,
        )
        return calls

    @staticmethod
    def _oulad_values(report):
        return {metric.name: metric.oulad_value for metric in report.metrics}

    def test_both_filters_reach_the_targets(self, tmp_path, simulation_calls):
        _write_tables(tmp_path, _with_second_presentation(_base_tables()))

        report = validate_against_oulad(
            {}, str(tmp_path), n_students=10, seed=42,
            validation_modules=frozenset({"AAA"}),
            validation_presentations=frozenset({"2026J"}),
        )

        assert self._oulad_values(report) == {
            "dropout_rate": 0.0,
            "gpa_mean": 0.6,
            "engagement_cv": 0.3333,
        }
        assert len(simulation_calls) == 1

    def test_empty_module_set_raises_before_the_simulation(self, tmp_path, simulation_calls):
        _write_tables(tmp_path, _base_tables())

        with pytest.raises(ValueError, match=EMPTY_SELECTION):
            validate_against_oulad(
                {}, str(tmp_path), n_students=10, validation_modules=frozenset(),
            )

        assert simulation_calls == []

    def test_default_uses_the_validation_modules(self, tmp_path, simulation_calls):
        """CCC and GGG are selected: scores 90 and 70, clicks 100 and 300."""
        tables = _with_extra_rows(_base_tables(), "studentInfo", ("GGG", "2026J", 2, "F", "N", "Pass"))
        tables = _with_extra_rows(tables, "assessments", (44, "GGG", "2026J"))
        tables = _with_extra_rows(tables, "studentAssessment", (44, 2, 70))
        tables = _with_extra_rows(tables, "studentVle", ("GGG", "2026J", 2, 0, 300))
        _write_tables(tmp_path, tables)

        report = validate_against_oulad(
            {}, str(tmp_path), n_students=10, validation_modules=None,
        )

        assert report.validation_modules == VALIDATION_MODULES
        assert self._oulad_values(report) == {
            "dropout_rate": 0.0, "gpa_mean": 3.2, "engagement_cv": 0.5,
        }
        used = [args[2] for args, kwargs in simulation_calls]
        assert 42 not in used
        assert len(set(used)) == len(used) >= 2
        assert tuple(used) == report.validation_seeds

    def test_log_lists_the_selected_modules_in_sorted_order(self, tmp_path, simulation_calls, caplog):
        tables = _with_extra_rows(_base_tables(), "studentInfo", ("GGG", "2026J", 2, "F", "N", "Pass"))
        tables = _with_extra_rows(tables, "assessments", (44, "GGG", "2026J"))
        tables = _with_extra_rows(tables, "studentAssessment", (44, 2, 70))
        tables = _with_extra_rows(tables, "studentVle", ("GGG", "2026J", 2, 0, 300))
        _write_tables(tmp_path, tables)

        with caplog.at_level(logging.INFO, logger="synthed.analysis.oulad_validator"):
            validate_against_oulad({}, str(tmp_path), n_students=10, validation_modules=None)

        targets = [m for m in caplog.messages if m.startswith("Validation targets")]
        assert len(targets) == 1
        assert targets[0].startswith("Validation targets (modules ['CCC', 'GGG'], presentations None): ")

    def test_one_enrollment_has_no_engagement_spread_to_compare(self, tmp_path, simulation_calls):
        """CCC has one enrollment, so its engagement CV is 0 and no relative error exists."""
        _write_tables(tmp_path, _base_tables())

        with pytest.raises(ValueError, match="engagement_cv.*reference value is 0"):
            validate_against_oulad({}, str(tmp_path), n_students=10, validation_modules=None)

        assert simulation_calls == []

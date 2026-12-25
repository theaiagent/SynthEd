"""The CI badge counts a test as passed only when it ran and did not fail."""

from __future__ import annotations

import pytest

from scripts.test_badge import badge, main, parse_junit_counts

_ONE_SUITE = '<testsuites><testsuite tests="969" failures="0" errors="0" skipped="3"/></testsuites>'


def _report(tmp_path, xml: str):
    path = tmp_path / "junit.xml"
    path.write_text(xml, encoding="utf-8")
    return path


def test_badge_separates_skipped_from_passed(tmp_path):
    counts = parse_junit_counts(_report(tmp_path, _ONE_SUITE))

    assert counts == {"total": 969, "passed": 966, "failed": 0, "errors": 0, "skipped": 3}
    assert badge(counts) == ("966/969 passed, 3 skipped", "brightgreen")


def test_single_testsuite_root(tmp_path):
    xml = '<testsuite tests="10" failures="1" errors="2" skipped="3"/>'

    assert parse_junit_counts(_report(tmp_path, xml)) == {
        "total": 10, "passed": 4, "failed": 1, "errors": 2, "skipped": 3,
    }


def test_several_suites_are_added(tmp_path):
    xml = (
        '<testsuites tests="15" failures="1" errors="1" skipped="2">'
        '<testsuite tests="10" failures="1" errors="0" skipped="2"/>'
        '<testsuite tests="5" failures="0" errors="1" skipped="0"/>'
        "</testsuites>"
    )

    assert parse_junit_counts(_report(tmp_path, xml)) == {
        "total": 15, "passed": 11, "failed": 1, "errors": 1, "skipped": 2,
    }


def test_parent_suite_is_not_added_to_its_children(tmp_path):
    xml = (
        "<testsuites>"
        '<testsuite name="all" tests="7" failures="1" errors="0" skipped="1">'
        '<testsuite name="a" tests="4" failures="1" errors="0" skipped="0"/>'
        '<testsuite name="b" tests="3" failures="0" errors="0" skipped="1">'
        '<testcase name="one"/></testsuite>'
        "</testsuite>"
        '<testsuite name="other" tests="2"/>'
        "</testsuites>"
    )

    assert parse_junit_counts(_report(tmp_path, xml)) == {
        "total": 9, "passed": 7, "failed": 1, "errors": 0, "skipped": 1,
    }


def test_nested_suites_under_a_testsuite_root(tmp_path):
    xml = (
        '<testsuite tests="6" skipped="1">'
        '<testsuite tests="4" skipped="1"/><testsuite tests="2"/>'
        "</testsuite>"
    )

    assert parse_junit_counts(_report(tmp_path, xml))["passed"] == 5


def test_missing_counts_are_zero(tmp_path):
    assert parse_junit_counts(_report(tmp_path, '<testsuite tests="4"/>')) == {
        "total": 4, "passed": 4, "failed": 0, "errors": 0, "skipped": 0,
    }


def test_all_skipped_is_green_with_nothing_passed(tmp_path):
    counts = parse_junit_counts(_report(tmp_path, '<testsuite tests="3" skipped="3"/>'))

    assert counts["passed"] == 0
    assert badge(counts) == ("0/3 passed, 3 skipped", "brightgreen")


@pytest.mark.parametrize(("xml", "message"), [
    ('<testsuite tests="9" failures="2" skipped="1"/>', "6/9 passed (2 failed), 1 skipped"),
    ('<testsuite tests="9" errors="1"/>', "8/9 passed (1 error), 0 skipped"),
    ('<testsuite tests="9" failures="2" errors="2" skipped="3"/>', "2/9 passed (2 failed, 2 errors), 3 skipped"),
])
def test_failures_and_errors_turn_the_badge_red(tmp_path, xml, message):
    assert badge(parse_junit_counts(_report(tmp_path, xml))) == (message, "red")


@pytest.mark.parametrize(("xml", "message"), [
    ("<testsuites/>", "holds no testsuite"),
    ("<report/>", "expected a testsuite or testsuites root"),
    ('<testsuite tests="2" failures="1" errors="1" skipped="1"/>', "inconsistent counts"),
    ('<testsuite tests="-1"/>', "tests=-1 is negative"),
    ('<testsuite tests="3" skipped="-1"/>', "skipped=-1 is negative"),
    ('<testsuite tests="many"/>', "tests='many' is not an integer"),
])
def test_unusable_reports_are_rejected(tmp_path, xml, message):
    with pytest.raises(ValueError, match=message):
        parse_junit_counts(_report(tmp_path, xml))


def test_main_appends_the_badge_to_the_environment_file(tmp_path):
    env_file = tmp_path / "github_env"
    env_file.write_text("EARLIER=1\n", encoding="utf-8")

    main(["--junit", str(_report(tmp_path, _ONE_SUITE)), "--github-env", str(env_file)])

    assert env_file.read_text(encoding="utf-8") == (
        "EARLIER=1\nBADGE_MSG=966/969 passed, 3 skipped\nBADGE_COLOR=brightgreen\n"
    )

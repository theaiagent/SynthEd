"""Compute the CI test badge from a JUnit XML report.

Usage:
    python scripts/test_badge.py --junit test-results.xml --github-env "$GITHUB_ENV"

The badge counts a test as passed only when it ran and neither failed nor
raised an error: ``passed = tests - failures - errors - skipped``.
"""

from __future__ import annotations

import argparse
import logging
import xml.etree.ElementTree as ET
from pathlib import Path

logger = logging.getLogger(__name__)

_COUNTED = ("tests", "failures", "errors", "skipped")


def _count(suite: ET.Element, name: str) -> int:
    """One count of a testsuite element; a missing attribute is 0."""
    raw = suite.attrib.get(name, "0")
    try:
        value = int(raw)
    except ValueError:
        raise ValueError(f"testsuite {name}={raw!r} is not an integer") from None
    if value < 0:
        raise ValueError(f"testsuite {name}={value} is negative")
    return value


def _leaf_suites(root: ET.Element) -> list[ET.Element]:
    """Testsuite elements that hold no other testsuite.

    A parent suite repeats the totals of its children, so only the innermost
    suites are counted.
    """
    return [suite for suite in root.iter("testsuite") if suite.find(".//testsuite") is None]


def parse_junit_counts(path: str | Path) -> dict[str, int]:
    """Count the tests of a JUnit XML report by result.

    Args:
        path: A report whose root is ``testsuite`` or ``testsuites``.

    Returns:
        ``total``, ``passed``, ``failed``, ``errors`` and ``skipped``; ``total``
        is the ``tests`` count of the report and the other four add up to it.
        pytest counts an expected failure (xfail) as skipped, and a test that
        passes and then fails in teardown as two tests, one of them an error.

    Raises:
        ValueError: If the root is neither element, if no testsuite is found, if a
            count is not a non-negative integer, or if failures, errors and
            skips together exceed the number of tests.
    """
    root = ET.parse(path).getroot()
    if root.tag not in ("testsuite", "testsuites"):
        raise ValueError(f"expected a testsuite or testsuites root, got {root.tag!r}")
    suites = _leaf_suites(root)
    if not suites:
        raise ValueError("the report holds no testsuite")
    total, failed, errors, skipped = (
        sum(_count(suite, name) for suite in suites) for name in _COUNTED
    )
    passed = total - failed - errors - skipped
    if passed < 0:
        raise ValueError(
            f"inconsistent counts: {failed} failures, {errors} errors and "
            f"{skipped} skipped out of {total} tests"
        )
    return {"total": total, "passed": passed, "failed": failed, "errors": errors, "skipped": skipped}


def badge(counts: dict[str, int]) -> tuple[str, str]:
    """Badge message and colour for the counts of :func:`parse_junit_counts`.

    The badge is green when nothing failed and nothing raised an error;
    skipped tests do not change the colour and are always stated.
    """
    message = f"{counts['passed']}/{counts['total']} passed"
    problems = []
    if counts["failed"]:
        problems.append(f"{counts['failed']} failed")
    if counts["errors"]:
        problems.append(f"{counts['errors']} error{'' if counts['errors'] == 1 else 's'}")
    if problems:
        message += f" ({', '.join(problems)})"
    message += f", {counts['skipped']} skipped"
    return message, "red" if problems else "brightgreen"


def main(argv: list[str] | None = None) -> None:
    """Write ``BADGE_MSG`` and ``BADGE_COLOR`` to the environment file of the CI job."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--junit", required=True, help="JUnit XML report written by pytest")
    parser.add_argument("--github-env", required=True, help="File that receives BADGE_MSG and BADGE_COLOR")
    parser.add_argument("--test-outcome", choices=("success", "failure"), default="success",
                        help="Outcome of the pytest step, including failures absent from a partial report")
    args = parser.parse_args(argv)

    message, color = badge(parse_junit_counts(args.junit))
    if args.test_outcome == "failure" and color != "red":
        message += " (pytest failed)"
        color = "red"
    with open(args.github_env, "a", encoding="utf-8") as env_file:
        env_file.write(f"BADGE_MSG={message}\nBADGE_COLOR={color}\n")
    logger.info("Badge: %s (%s)", message, color)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()

"""Tests for the source-derived test counts in doc_facts."""

from __future__ import annotations

import re
import warnings

import pytest

from synthed import doc_facts


@pytest.fixture()
def count_tests(tmp_path, monkeypatch):
    """Return a function that counts the tests of a one-file repository."""
    analysis = tmp_path / "synthed" / "analysis"
    analysis.mkdir(parents=True)
    (analysis / "sobol_sensitivity.py").write_text("", encoding="utf-8")
    (analysis / "pairs.py").write_text(
        'PAIRS: tuple[tuple[str, str], ...] = (("a", "b"), ("c", "d"), ("e", "f"))\n',
        encoding="utf-8",
    )
    (tmp_path / "tests").mkdir()
    monkeypatch.setattr(doc_facts, "_ROOT", tmp_path)

    def _count(source: str) -> int:
        (tmp_path / "tests" / "test_sample.py").write_text(source, encoding="utf-8")
        return doc_facts.collect().test_count

    return _count


def test_named_constants_in_the_same_file_are_expanded(count_tests):
    source = (
        "import pytest\n"
        "_SEEDS = (42, 7, 123)\n"
        '_MODES: list[str] = ["a", "b"]\n'
        '@pytest.mark.parametrize("mode", _MODES)\n'
        '@pytest.mark.parametrize("seed", _SEEDS)\n'
        "def test_sample(seed, mode): ...\n"
    )
    assert count_tests(source) == 6


@pytest.mark.parametrize("imported, used", [("PAIRS", "PAIRS"), ("PAIRS as _P", "_P")])
def test_constants_imported_from_the_package_are_expanded(count_tests, imported, used):
    source = (
        "import pytest\n"
        f"from synthed.analysis.pairs import {imported}\n"
        f'@pytest.mark.parametrize("low, high", {used})\n'
        "def test_sample(low, high): ...\n"
    )
    assert count_tests(source) == 3


def test_values_passed_by_keyword_are_expanded(count_tests):
    source = (
        "import pytest\n"
        '@pytest.mark.parametrize("x", argvalues=[1, 2])\n'
        "def test_sample(x): ...\n"
    )
    assert count_tests(source) == 2


def test_inline_lists_and_plain_tests_do_not_warn(count_tests):
    source = (
        "import pytest\n"
        '@pytest.mark.parametrize("x", [1, 2])\n'
        "def test_inline(x): ...\n"
        "def test_plain(): ...\n"
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert count_tests(source) == 3


@pytest.mark.parametrize("values", ["range(8)", "[*_SEEDS]", "_UNKNOWN"])
def test_values_that_cannot_be_counted_are_reported(count_tests, values):
    source = (
        "import pytest\n"
        "_SEEDS = (42, 7, 123)\n"
        f'@pytest.mark.parametrize("x", {values})\n'
        "def test_sample(x): ...\n"
    )
    with pytest.warns(UserWarning, match=f"test_sample.*{re.escape(values)}"):
        assert count_tests(source) == 1

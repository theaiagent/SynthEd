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
    (analysis / "__init__.py").write_text("LEVELS = [1, 2]\n", encoding="utf-8")
    (analysis / "loop_a.py").write_text(
        "VALUES = (1, 2)\nfrom synthed.analysis.loop_b import VALUES\n", encoding="utf-8")
    (analysis / "loop_b.py").write_text(
        "from synthed.analysis.loop_a import VALUES\n", encoding="utf-8")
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


def test_constants_defined_in_a_package_init_are_expanded(count_tests):
    source = (
        "import pytest\n"
        "from synthed.analysis import LEVELS\n"
        '@pytest.mark.parametrize("x", LEVELS)\n'
        "def test_sample(x): ...\n"
    )
    assert count_tests(source) == 2


def test_the_value_bound_when_the_decorator_runs_is_used(count_tests):
    source = (
        "import pytest\n"
        "_FIRST = [0]\n"
        "_VALUES = _FIRST\n"
        "_FIRST = [0, 1]\n"
        '@pytest.mark.parametrize("x", _VALUES)\n'
        "def test_sample(x): ...\n"
        "_VALUES = [0, 1, 2]\n"
    )
    assert count_tests(source) == 1


@pytest.mark.parametrize("change", [
    "if pytest: _VALUES = [1, 2, 3]",
    "_VALUES += [3]",
    "_VALUES.append(3)",
    "_LAST = _VALUES.pop()",
    "_VALUES[2:] = [3]",
    "try: from synthed.analysis import LEVELS as _VALUES\nexcept ImportError: pass",
])
def test_values_that_may_have_changed_are_reported(count_tests, change):
    source = (
        "import pytest\n"
        "_VALUES = [1, 2]\n"
        f"{change}\n"
        '@pytest.mark.parametrize("x", _VALUES)\n'
        "def test_sample(x): ...\n"
    )
    with pytest.warns(UserWarning, match="test_sample.*_VALUES"):
        assert count_tests(source) == 1


def test_statements_that_only_read_the_values_do_not_warn(count_tests):
    source = (
        "import pytest\n"
        "_VALUES = [1, 2]\n"
        "assert len(_VALUES) == 2\n"
        "_NAMES = {value: str(value) for value in _VALUES}\n"
        '@pytest.mark.parametrize("x", _VALUES)\n'
        "def test_sample(x): ...\n"
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert count_tests(source) == 2


def test_a_circular_import_is_reported(count_tests):
    source = (
        "import pytest\n"
        "from synthed.analysis.loop_a import VALUES\n"
        '@pytest.mark.parametrize("x", VALUES)\n'
        "def test_sample(x): ...\n"
    )
    with pytest.warns(UserWarning, match="test_sample.*VALUES"):
        assert count_tests(source) == 1


@pytest.mark.parametrize("arguments", ['"x", **_OPTIONS', "*_OPTIONS", '*_OPTIONS, [1, 2]'])
def test_unpacked_arguments_are_reported(count_tests, arguments):
    source = (
        "import pytest\n"
        f"@pytest.mark.parametrize({arguments})\n"
        "def test_sample(x): ...\n"
    )
    with pytest.warns(UserWarning, match="test_sample.*_OPTIONS"):
        assert count_tests(source) == 1

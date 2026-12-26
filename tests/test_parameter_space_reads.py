"""Every constant offered for sensitivity analysis is read by the simulation."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import synthed
from synthed.analysis.auto_bounds import auto_bounds
from synthed.analysis.sobol_sensitivity import SOBOL_PARAMETER_SPACE, SobolAnalyzer, SobolParameter

_PACKAGE = Path(synthed.__file__).parent
# Places that list or check a constant without using its value in the simulation.
_NOT_A_USE = frozenset({"__post_init__"})
_CONSTANT_PREFIXES = frozenset({
    "engine", "tinto", "bean", "kember", "baulke", "sdt", "rovai", "garrison",
    "gonzalez", "moore", "epstein",
})


class _Reads(ast.NodeVisitor):
    """Collect attribute reads and the function each one happens in."""

    def __init__(self) -> None:
        self.stack: list[str] = []
        self.reads: dict[str, set[str]] = {}     # attribute -> enclosing functions
        self.references: set[str] = set()        # every name or attribute that is used

    def _function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    visit_FunctionDef = _function
    visit_AsyncFunctionDef = _function

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if isinstance(node.ctx, ast.Load):
            self.reads.setdefault(node.attr, set()).add(self.stack[-1] if self.stack else "")
            self.references.add(node.attr)
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load):
            self.references.add(node.id)


def _collect() -> _Reads:
    reads = _Reads()
    for path in sorted(_PACKAGE.rglob("*.py")):
        if "analysis" in path.relative_to(_PACKAGE).parts[:1]:
            continue  # the parameter lists themselves are not a use
        reads.visit(ast.parse(path.read_text(encoding="utf-8")))
    return reads


def _class_level_names() -> dict[str, int]:
    """Count the classes that define each name in their body."""
    counts: dict[str, int] = {}
    for path in sorted(_PACKAGE.rglob("*.py")):
        for cls in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(cls, ast.ClassDef):
                continue
            names = set()
            for statement in cls.body:
                if isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
                    names.add(statement.target.id)
                elif isinstance(statement, ast.Assign):
                    names |= {t.id for t in statement.targets if isinstance(t, ast.Name)}
            for name in names:
                counts[name] = counts.get(name, 0) + 1
    return counts


def _unread(names: list[str]) -> list[str]:
    """Offered constants that no referenced function reads.

    Reads are matched by attribute name, not by owning class, and a function
    counts as reached when its name is used anywhere, so this is a lower bound.
    ``test_offered_constant_names_belong_to_one_class`` keeps the name match sound.
    """
    reads = _collect()
    unread = []
    for name in names:
        prefix, _, attr = name.partition(".")
        if prefix not in _CONSTANT_PREFIXES:
            continue
        functions = reads.reads.get(attr, set()) - _NOT_A_USE
        # A read inside a function that nothing refers to is not reached either.
        if not any(f == "" or f in reads.references for f in functions):
            unread.append(name)
    return unread


class TestOfferedConstantsAreRead:
    def test_sobol_space_offers_only_constants_the_simulation_reads(self):
        assert _unread([p.name for p in SOBOL_PARAMETER_SPACE]) == []

    def test_auto_bounds_offers_only_constants_the_simulation_reads(self):
        assert _unread([p.name for p in auto_bounds()]) == []

    def test_offered_constant_names_belong_to_one_class(self):
        """A name shared by two classes would let a read of one hide the other."""
        counts = _class_level_names()
        offered = {p.name for p in SOBOL_PARAMETER_SPACE} | {p.name for p in auto_bounds()}
        shared = sorted(
            name for name in offered
            if name.partition(".")[0] in _CONSTANT_PREFIXES
            and counts.get(name.partition(".")[2], 0) != 1
        )
        assert shared == []

    @pytest.mark.parametrize("name", [
        "kember._TIME_DISCOUNT_FACTOR",
        "gonzalez._DROPOUT_THRESHOLD",
        "baulke._NONFIT_GPA_THRESHOLD",
        "baulke._TRIGGER_GPA_THRESHOLD",
        "baulke._TRIGGER_FINANCIAL_THRESHOLD",
    ])
    def test_constants_without_effect_are_not_offered(self, name):
        offered = {p.name for p in SOBOL_PARAMETER_SPACE} | {p.name for p in auto_bounds()}
        assert name not in offered

    def test_the_check_sees_a_constant_that_nothing_reads(self):
        assert _unread(["kember._NO_SUCH_CONSTANT", "kember._QUALITY_FACTOR"]) == [
            "kember._NO_SUCH_CONSTANT",
        ]

    @pytest.mark.parametrize("name", [
        "kember._TIME_DISCOUNT_FACTOR",
        "gonzalez._DROPOUT_THRESHOLD",
        "baulke._TRIGGER_FINANCIAL_THRESHOLD",
        "grading.noise_std",
    ])
    def test_a_removed_name_is_rejected_as_a_custom_parameter(self, name):
        """Screening a name that changes nothing would report an index of zero as a finding."""
        with pytest.raises(ValueError, match=name.partition(".")[2]):
            SobolAnalyzer(n_students=10, parameters=(SobolParameter(name, 0.1, 0.2, "removed"),))

"""SynthEd report generation module.

Install the optional report dependencies with ``pip install "synthedu[report]"``
(``jinja2``, ``plotly`` and ``playwright``) and the browser with
``python -m playwright install chromium``. The browser is never downloaded at
runtime.

Importing this package works without those dependencies:
``ReportRenderingError`` is always available, and ``ReportGenerator`` is
exported whenever ``plotly`` can be imported. ``jinja2`` and ``playwright``
are only needed when a report is rendered; a missing renderer then raises
``ReportRenderingError`` instead of producing an incomplete report.
"""
from __future__ import annotations

from .errors import INSTALL_HINT, ReportRenderingError

_OPTIONAL_DEPS = ("jinja2", "plotly", "playwright")

__all__: list[str] = ["ReportRenderingError"]

_import_error: ImportError | None = None

try:
    from .generator import ReportGenerator  # noqa: F401
    __all__.append("ReportGenerator")
except ImportError as exc:
    # Only swallow missing optional deps; re-raise real bugs
    if (exc.name or "").partition(".")[0] not in _OPTIONAL_DEPS:
        raise
    _import_error = exc


def __getattr__(name: str):
    """Explain how to install the report dependencies when they are missing."""
    if name == "ReportGenerator" and _import_error is not None:
        raise ImportError(
            f"ReportGenerator is unavailable: {_import_error}. {INSTALL_HINT}"
        ) from _import_error
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

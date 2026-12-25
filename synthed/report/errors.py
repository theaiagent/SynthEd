"""Exceptions raised by the SynthEd report generator.

This module has no third-party imports so the exception can be imported and
caught even when the optional report dependencies are not installed.
"""

from __future__ import annotations

INSTALL_HINT = (
    'Install the report dependencies with `pip install "synthedu[report]"` '
    "and the browser with `python -m playwright install chromium`."
)


class ReportRenderingError(RuntimeError):
    """Raised when a report cannot be rendered completely.

    The report generator is strict: a chart or document that cannot be
    rendered aborts the whole report instead of producing a document with
    missing images. The original failure is available as ``__cause__``.
    """


def describe_failure(exc: BaseException) -> str:
    """Return a one-line description of a renderer failure.

    A missing package is reported by module name, while any other failure is
    summarised by its exception type and the first line of its message
    (browser errors can span many lines).
    """
    if isinstance(exc, ImportError):
        return f"a required package could not be imported ({exc})"
    text = str(exc).strip()
    first_line = text.splitlines()[0] if text else ""
    return f"{type(exc).__name__}: {first_line}" if first_line else type(exc).__name__

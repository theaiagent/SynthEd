"""Enrollment at term close, before the next registration takes effect."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from .state import SimulationState

if TYPE_CHECKING:
    from .semester import SemesterResult


class EnrollmentRoster(dict[str, SimulationState]):
    """Mark an enrollment-aware roster even when nobody attended this term."""


@dataclass(frozen=True)
class EnrollmentRecord:
    """One student's status in a term, including terms without any courses."""

    status: Literal["enrolled", "not_registered", "withdrawn", "removed"]
    pending_nonrenewal: bool = False


@dataclass
class EnrollmentState(SimulationState):
    """An actual term of study. Absent students have only an EnrollmentRecord."""

    enrollment: EnrollmentRecord = field(
        default_factory=lambda: EnrollmentRecord("enrolled"), init=False,
    )

    def close_term(self, last_week: int, *, completed: bool) -> None:
        """Preserve actual withdrawals and defer a final behavioral decision."""
        if (
            completed and self.withdrawal_reason is None
            and self.dropout_week == last_week and self.dropout_phase == 5
        ):
            self.has_dropped_out = False
            self.dropout_week = None
        if self.has_dropped_out:
            self.enrollment = EnrollmentRecord("withdrawn")
        elif completed and self.dropout_phase in (4, 5):
            self.enrollment = EnrollmentRecord("enrolled", pending_nonrenewal=True)


def enrollment_snapshot(
    states: Mapping[str, SimulationState],
    previous: SemesterResult | None,
) -> dict[str, EnrollmentRecord]:
    """Retain the entire cohort without carrying academic records into gaps."""
    snapshot: dict[str, EnrollmentRecord] = {}
    if previous is not None and previous.enrollment is not None:
        snapshot.update(previous.enrollment)
        for sid, prior in previous.states.items():
            # Nonfatal events remain withdrawals in the term they happened.
            # Treating the next missed registration as temporary is an assumption.
            if snapshot[sid].pending_nonrenewal or prior.withdrawal_reason not in (None, "death"):
                snapshot[sid] = EnrollmentRecord("not_registered")
    for sid, state in states.items():
        if not isinstance(state, EnrollmentState):
            raise ValueError("model_enrollment requires enrollment-aware student states")
        snapshot[sid] = state.enrollment
    return snapshot


def require_legacy_states(
    states: Mapping[str, SimulationState],
    semester_states: Sequence[Mapping[str, SimulationState]] | None = None,
) -> None:
    """Block consumers that treat the last attended term as current enrollment."""
    for group in (states, *(semester_states or ())):
        if isinstance(group, EnrollmentRoster) or any(isinstance(s, EnrollmentState) for s in group.values()):
            raise ValueError(
                "This output does not yet support model_enrollment. "
                "Read the enrollment records from the simulation results."
            )

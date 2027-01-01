"""Enrollment at term close, before the next registration takes effect."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from numbers import Integral
from typing import TYPE_CHECKING, Literal

import numpy as np

from ..utils.validation import validate_unit_interval
from .state import SimulationState

if TYPE_CHECKING:
    from .semester import SemesterResult


@dataclass(frozen=True)
class EnrollmentConfig:
    """Institutional assumptions used only when model_enrollment is enabled."""

    return_threshold: float = 0.40
    removal_after: int = 4

    def __post_init__(self) -> None:
        if isinstance(self.return_threshold, np.timedelta64):
            raise ValueError("return_threshold must be a number between 0 and 1")
        validate_unit_interval(self.return_threshold, "return_threshold")
        n = self.removal_after
        if not isinstance(n, Integral) or isinstance(n, (bool, np.timedelta64)) or n < 1:
            raise ValueError("removal_after must be a positive integer")

    def to_dict(self) -> dict[str, float | int]:
        """Write accepted numeric scalar types as JSON numbers."""
        return {"return_threshold": float(self.return_threshold), "removal_after": int(self.removal_after)}


class EnrollmentRoster(dict[str, SimulationState]):
    """Mark an enrollment-aware roster even when nobody attended this term."""


class SingleTermRoster(EnrollmentRoster):
    """A standalone engine result covers the entire population for one term."""


class EnrollmentFinalRoster(EnrollmentRoster):
    """Last attended states from multiple terms, never a single presentation."""


@dataclass(frozen=True)
class EnrollmentRecord:
    """One student's status in a term, including terms without any courses."""

    status: Literal["enrolled", "not_registered", "withdrawn", "removed"]
    pending_nonrenewal: bool = False
    returned: bool = False
    ever_left: bool = False
    consecutive_misses: int = 0

    def starts_absence(self, state: SimulationState) -> bool:
        """Nonfatal life events allow a gap after the original withdrawal term."""
        return self.pending_nonrenewal or state.withdrawal_reason not in (None, "death")

    def miss_registration(self, limit: int) -> EnrollmentRecord:
        """Count only registrations actually missed, including the first one."""
        misses = self.consecutive_misses + 1
        return EnrollmentRecord(
            "removed" if misses >= limit else "not_registered",
            ever_left=True, consecutive_misses=misses,
        )


@dataclass
class EnrollmentState(SimulationState):
    """An actual term of study. Absent students have only an EnrollmentRecord."""

    enrollment: EnrollmentRecord = field(
        default_factory=lambda: EnrollmentRecord("enrolled"), init=False,
    )

    def close_term(self, last_week: int, *, completed: bool, misses_registration: bool = True) -> None:
        """Preserve actual withdrawals and defer a final behavioral decision.

        ``misses_registration`` applies only to a student who finishes in phase 4.
        A phase 5 decision in the last week always leads to nonrenewal.
        """
        if (
            completed and self.withdrawal_reason is None
            and self.dropout_week == last_week and self.dropout_phase == 5
        ):
            self.has_dropped_out = False
            self.dropout_week = None
        if self.has_dropped_out:
            self.enrollment = EnrollmentRecord("withdrawn", ever_left=True)
        elif completed and (self.dropout_phase == 5 or (self.dropout_phase == 4 and misses_registration)):
            self.enrollment = EnrollmentRecord("enrolled", pending_nonrenewal=True)


def enrollment_snapshot(
    states: Mapping[str, SimulationState],
    previous: SemesterResult | None,
    *,
    config: EnrollmentConfig = EnrollmentConfig(),
) -> dict[str, EnrollmentRecord]:
    """Count a miss only if the student did not enter the new term."""
    prior = previous.enrollment if previous is not None and previous.enrollment is not None else {}
    snapshot = dict(prior)
    if previous is not None:
        for sid, row in prior.items():
            if sid in states:
                continue
            if row.status == "not_registered" or (
                sid in previous.states and row.starts_absence(previous.states[sid])
            ):
                snapshot[sid] = row.miss_registration(config.removal_after)
            elif row.returned:
                # A permanent withdrawal in a return term stays withdrawn.
                snapshot[sid] = replace(row, returned=False)
    for sid, state in states.items():
        if not isinstance(state, EnrollmentState):
            raise ValueError("model_enrollment requires enrollment-aware student states")
        record = state.enrollment
        last = prior.get(sid)
        if last is not None and last.ever_left:
            # A return is an event even if the student withdrew again that term.
            record = replace(record, returned=last.status == "not_registered", ever_left=True)
        snapshot[sid] = record
    return snapshot


def require_legacy_states(
    states: Mapping[str, SimulationState],
    semester_states: Sequence[Mapping[str, SimulationState]] | None = None,
) -> None:
    """Block consumers that treat the last attended term as current enrollment."""
    for group in (states, *(semester_states or ())):
        if isinstance(group, EnrollmentRoster) or any(isinstance(s, EnrollmentState) for s in group.values()):
            raise ValueError(
                "With model_enrollment, supply the enrollment records from the simulation "
                "results. Last attended states alone cannot identify the current roster."
            )


def current_dropouts(
    states: Mapping[str, SimulationState], enrollment: Mapping[str, EnrollmentRecord] | None,
) -> set[str]:
    """Classify the full cohort at observation time, including students away."""
    if enrollment is None and isinstance(states, SingleTermRoster):
        enrollment = enrollment_snapshot(states, None)
    if enrollment is None:
        require_legacy_states(states)
        return {sid for sid, state in states.items() if getattr(state, "has_dropped_out", False)}
    if enrollment.keys() != states.keys():
        raise ValueError("Enrollment and last attended states must cover the same cohort")
    return {sid for sid, row in enrollment.items() if row.status != "enrolled"}

"""
OULAD-compatible mapping constants and pure transformation functions.

Maps SynthEd's internal data model to the Open University Learning Analytics
Dataset (OULAD) schema. All functions are pure (no I/O, no side effects).
"""

from __future__ import annotations

import numpy as np


# ─────────────────────────────────────────────
# Column definitions (exact OULAD header order)
# ─────────────────────────────────────────────

COURSES_COLUMNS: tuple[str, ...] = (
    "code_module", "code_presentation", "module_presentation_length",
)

ASSESSMENTS_COLUMNS: tuple[str, ...] = (
    "code_module", "code_presentation", "id_assessment",
    "assessment_type", "date", "weight",
)

VLE_COLUMNS: tuple[str, ...] = (
    "id_site", "code_module", "code_presentation",
    "activity_type", "week_from", "week_to",
)

STUDENT_INFO_COLUMNS: tuple[str, ...] = (
    "code_module", "code_presentation", "id_student", "gender",
    "region", "highest_education", "imd_band", "age_band",
    "num_of_prev_attempts", "studied_credits", "disability", "final_result",
)

STUDENT_REGISTRATION_COLUMNS: tuple[str, ...] = (
    "code_module", "code_presentation", "id_student",
    "date_registration", "date_unregistration",
)

STUDENT_ASSESSMENT_COLUMNS: tuple[str, ...] = (
    "id_assessment", "id_student", "date_submitted", "is_banked", "score",
)

STUDENT_VLE_COLUMNS: tuple[str, ...] = (
    "code_module", "code_presentation", "id_student",
    "id_site", "date", "sum_click",
)


# ─────────────────────────────────────────────
# Mapping constants
# ─────────────────────────────────────────────

# OULAD regions. The weights are placeholders without a documented source; they are not
# the observed OULAD distribution
_OULAD_REGIONS: tuple[str, ...] = (
    "East Anglian Region", "East Midlands Region", "Ireland",
    "London Region", "North Region", "North Western Region",
    "Scotland", "South East Region", "South Region",
    "South West Region", "Wales", "West Midlands Region",
    "Yorkshire Region",
)

_REGION_WEIGHTS: tuple[float, ...] = (
    0.06, 0.08, 0.04, 0.13, 0.07, 0.09,
    0.06, 0.12, 0.08, 0.07, 0.05, 0.08, 0.07,
)

# Education level mapping: the labels keep the model's order
# high_school < associate < bachelor and do not claim equivalent qualifications
_EDUCATION_MAP: dict[str, str] = {
    "high_school": "Lower Than A Level",
    "associate": "A Level or Equivalent",
    "bachelor": "HE Qualification",
}

# Socioeconomic level to IMD band mapping
_IMD_BANDS_BY_SES: dict[str, tuple[str, ...]] = {
    "low": ("0-10%", "10-20%", "20-30%", "30-40%"),
    "middle": ("40-50%", "50-60%", "60-70%", "70-80%"),
    "high": ("80-90%", "90-100%"),
}

# Interaction type to VLE activity_type
_ACTIVITY_TYPE_MAP: dict[str, str] = {
    "lms_login": "homepage",
    "forum_read": "forumng",
    "forum_post": "forumng",
    "live_session": "oucollaborate",
}

# Final result vocabulary: the outcomes the grading engine assigns
_FINAL_RESULTS: frozenset[str] = frozenset({"Withdrawn", "Pass", "Fail", "Distinction"})


# ─────────────────────────────────────────────
# Pure mapping functions
# ─────────────────────────────────────────────

# Season of a semester name to the letter of an OULAD presentation. In OULAD, B
# is a presentation starting in February and J one starting in October (Kuzilek,
# Hlosta & Zdrahal, 2017, https://doi.org/10.1038/sdata.2017.171). Summer has no
# letter of its own; writing it as B is a convention of this exporter.
_PRESENTATION_SUFFIX: dict[str, str] = {"fall": "J", "spring": "B", "summer": "B"}


def semester_to_presentation(semester_name: str) -> str:
    """Convert SynthEd semester name to OULAD code_presentation.

    'Fall 2026' → '2026J', 'Spring 2026' → '2026B', 'Summer 2026' → '2026B'.
    The season is read without regard to case.

    Raises:
        ValueError: If the name is not a season of ``_PRESENTATION_SUFFIX``
            followed by a four-digit year. No code is made up for such a name.
    """
    parts = semester_name.split() if isinstance(semester_name, str) else []
    if len(parts) == 2:
        suffix = _PRESENTATION_SUFFIX.get(parts[0].lower())
        year = parts[1]
        if suffix is not None and len(year) == 4 and year.isascii() and year.isdecimal():
            return f"{year}{suffix}"
    shown = semester_name[:40] if isinstance(semester_name, str) else type(semester_name).__name__
    raise ValueError(
        f"semester_name {shown!r} has no OULAD presentation code; expected "
        "'Fall', 'Spring' or 'Summer' followed by a four-digit year, such as 'Fall 2026'"
    )


def age_to_band(age: int) -> str:
    """Convert integer age to OULAD age_band."""
    if age < 35:
        return "0-35"
    elif age < 55:
        return "35-55"
    return "55<="


# OULAD records gender as M or F only
OULAD_GENDERS: dict[str, str] = {"male": "M", "female": "F"}


def gender_to_oulad(gender: str) -> str:
    """Convert SynthEd gender to OULAD format: ``"male"`` to ``"M"``, ``"female"`` to ``"F"``.

    Raises:
        ValueError: For any other label, because OULAD has no value for it.
    """
    try:
        return OULAD_GENDERS[gender]
    except KeyError:
        raise ValueError(
            f"gender {gender!r} has no OULAD value; use {sorted(OULAD_GENDERS)}"
        ) from None


def education_to_oulad(prior_education_level: str) -> str:
    """Convert SynthEd education level to OULAD highest_education.

    The labels rise in the model's order of prior education, ``high_school`` <
    ``associate`` < ``bachelor``. They express that order, not equivalent qualifications.
    ``No Formal quals`` and ``Post Graduate Qualification`` are never returned.
    """
    return _EDUCATION_MAP.get(prior_education_level, "A Level or Equivalent")


def select_region(rng: np.random.Generator) -> str:
    """Select a UK region using placeholder weights, independently of the student."""
    idx = rng.choice(len(_OULAD_REGIONS), p=_REGION_WEIGHTS)
    return _OULAD_REGIONS[idx]


def select_imd_band(rng: np.random.Generator, socioeconomic_level: str) -> str:
    """Select an IMD band based on socioeconomic level."""
    bands = _IMD_BANDS_BY_SES.get(socioeconomic_level, _IMD_BANDS_BY_SES["middle"])
    return str(rng.choice(bands))


def map_final_result(outcome: str | None) -> str:
    """Return the grading engine's outcome as the OULAD final_result.

    The outcome is exported as assigned. Deriving a label from GPA here would
    override thresholds, missing-final and hurdle decisions made by grading.

    Raises:
        ValueError: If ``outcome`` is not one of the four assigned outcomes,
            including ``None`` for a state that grading has not finalized.
    """
    # The str check keeps an unhashable value from failing the set lookup.
    if not isinstance(outcome, str) or outcome not in _FINAL_RESULTS:
        raise ValueError(f"Invalid OULAD outcome: {outcome!r}")
    return outcome


def map_activity_type(interaction_type: str) -> str | None:
    """Map SynthEd interaction type to OULAD activity_type.

    Returns None for types that go to studentAssessment (not VLE).
    """
    if interaction_type in ("assignment_submit", "exam"):
        return None  # These go to studentAssessment, not VLE
    return _ACTIVITY_TYPE_MAP.get(interaction_type, "oucontent")


def click_heuristic(interaction_type: str, duration_minutes: float, metadata: dict) -> int:
    """Convert a SynthEd interaction record to OULAD sum_click count."""
    if interaction_type == "lms_login":
        return 1
    elif interaction_type == "forum_read":
        return max(1, int(duration_minutes / 3))
    elif interaction_type == "forum_post":
        post_length = metadata.get("post_length", 50)
        return max(1, int(post_length / 20))
    elif interaction_type == "live_session":
        return max(1, int(duration_minutes / 10))
    return max(1, int(duration_minutes / 5))


def student_id_to_int(display_id: str) -> int:
    """Convert SynthEd display_id (S-0001) to OULAD integer id_student."""
    try:
        return int(display_id.replace("S-", ""))
    except (ValueError, AttributeError):
        return 0

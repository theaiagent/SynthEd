# Proposed OULAD export across semesters

**Status** · Design for [#145](https://github.com/theaiagent/SynthEd/issues/145).
Only one presentation can be exported today. A combined export still fails
before the pipeline writes any files. This proposal needs maintainer review
and a separate implementation issue.

## Public interface and ownership

| Owner | Proposed change | Compatibility rule |
| --- | --- | --- |
| Frozen `PipelineConfig` | Append `oulad_presentations: tuple[str, ...] \| None = None`. Load a JSON list as a tuple and save it as a list. | Omission and null preserve existing configurations. Keep a supplied list through save/load even with export disabled. |
| Pipeline and dashboard | Validate at import and preflight. Show the exact list read-only until a widget supports it. Pass the full result into the exporter. | One semester uses `environment.semester_name` and the current `export_all`. Reject a conflicting list. With export enabled and multiple terms, require the list. |
| `SemesterResult` | Append `week_offset: int \| None = None` and `weeks: int \| None = None`. The runner records the actual offset and simulated length for every planned term, including empty terms. | Existing positional calls work. Missing provenance disqualifies a hand-built result from combined export. |
| `OuladExporter` | Add the method below. Validate the entire run before any writes. Return the seven table names mapped to the paths in one published generation. | Preserve the single-term file layout, date conventions and direct API. Keep the existing single-term checks on `export_all`. |

```python
def export_semesters(
    self, students: list[StudentPersona], result: MultiSemesterResult,
    environment: ODLEnvironment, *, presentations: tuple[str, ...],
) -> dict[str, str]: ...
```

Each item is a semester **name** in chronological input order. Require one per
planned semester and one matching snapshot per item. Apply
`semester_to_presentation` and require unique codes. Even distinct names such
as `Spring 2027` and `Summer 2027` collide as `2027B`. Do not infer a calendar
from the run date. In the one-term case, an optional list must contain only
the environment name. Reject non-string elements and a bare string.

## Snapshot, keys and dates

1. Read `result.semester_results` in order, with zero-based
   `semester_index` and one-based record metadata. Require integer offsets
   and positive integer lengths, excluding booleans. Start at offset 0.
   Each offset must be at least the previous offset plus the previous
   length. A week in a gap belongs to no term. Never infer offsets from
   a default semester length.
2. Build one cohort ID map with the single-term algorithm (#122). Keep
   unique positive display numbers and assign unused positive integers to
   the rest in internal ID order. Reject duplicate internal IDs. Reuse this
   map across absences and returns. Generate placeholder region and IMD
   once per person in a fresh export stream for a repeatable export.
3. For each term, read only its `states` and `records`. The full-cohort
   enrollment snapshot records absences too. Only actual entrants have
   academic states. A return produces new rows in the attended term.
   Never reconstruct attendance from `final_states` or flatten
   `all_records` against one catalog. Use the entrant's `courses_enrolled`
   and that term's `course_outcomes[course_id].outcome` (#170).
   A graded final-week nonrenewal keeps the grade. A midterm withdrawal
   keeps its `Withdrawn` outcome. Reject missing outcomes, including
   courses whose final lies outside the horizon, before opening any file.
4. Produce a catalog for **every** course and planned presentation, even
   with zero entrants. Assign assessment and site IDs in two independent
   sequences starting at 1 across the entire run, in presentation, course
   and existing catalog order. Resolve assessment events by presentation,
   module, local week and event type. Resolve sites by presentation, module
   and activity. Reject ambiguous, missing or inconsistent owners.
   `studentAssessment` has no presentation column. Its assessment ID alone
   must locate exactly one course and presentation.
   For the proposed combined path, use each term's simulated length to
   select events. A zero exam week means no exam. Omit assessments beyond
   that term, including a final whose catalog date would otherwise be blank.
   Keep the course and site rows even if there were no assessments or
   entrants. Reject duplicate assignment weeks within one course and
   presentation, since a submission cannot distinguish the two owners.
   Reject any record without a scheduled owner. A missing required course
   outcome still fails preflight under rule 3.
5. Work on copies. Convert record weeks and non-null withdrawal weeks with
   `local_week = global_week - week_offset`. Validate `1 <= local_week <= weeks`.
   Copy metadata before translating or removing the term tag. Keep
   `module_presentation_length = 7 * weeks`. Use the current event-day
   and submission-day functions with the local week. A late marker is one
   day after the start of the week at the earliest. Keep the final's
   catalog date blank. Require every populated day in `0..length-1`.
   Site availability remains in weeks, from 1 to `weeks`.
6. Two **proposed assumptions** reconcile the date range with the legacy
   placeholders. In the combined path only, use day 0 for registration
   and the last day of the local withdrawal week, `7 * local_week - 1`,
   for unregistration. Leave it blank when the course enrollment ran
   to completion. This removes unsimulated lead time and keeps last-week
   withdrawal inside the presentation. Single-term output keeps its
   current random registration day (−180 through −11) and `7 * dropout_week`,
   which can equal the length.

## Two-semester acceptance fixture

[The executable reference](../../tests/test_oulad_multisemester.py) writes
the two presentations **separately** through today's public API and checks
the seven tables, last-day activity, repeatability and the combined-export
guard. The expected union below describes the future acceptance test.
Independent exports restart catalog IDs and use the legacy registration
dates. Concatenating them would break assessment ownership.

Two courses, A then B, have exams in local week 2, no midterms, no
assignments and no live sessions. Use `grade_floor=0` in this fixture
to make raw qualities visible on a 100-point scale. S-0001 through S-0003
map to 1 through 3. These are hand-built course outcomes. The figure
0.20 or 0.80 is one exam quality, with no recalculation from transcript GPA.

| Name | Code | Offset | Global weeks | Course | Exam ID | Site IDs | Entrants |
| --- | --- | ---: | --- | --- | ---: | --- | --- |
| Fall 2026 | 2026J | 0 | 1–2 | A | 1 | 1–5 | 1, 2, 3 |
| Fall 2026 | 2026J | 0 | 1–2 | B | 2 | 6–10 | none |
| Spring 2027 | 2027B | 2 | 3–4 | A | 3 | 11–15 | 1 |
| Spring 2027 | 2027B | 2 | 3–4 | B | 4 | 16–20 | 3 |

Each row supplies one `courses` row of length 14, one `assessments` row
(Exam, blank date, weight 100), and five `vle` rows in order
(homepage, forumng, oucontent, resource, subpage), all weeks 1–2.

| Code | Student | Course | Result | Exit day | Exam ID | Quality → score | Login site | Login day |
| --- | ---: | --- | --- | ---: | ---: | --- | ---: | ---: |
| 2026J | 1 | A | Fail | | 1 | 0.20 → 20 | 1 | 13 |
| 2026J | 2 | A | Withdrawn | 6 | | | 1 | 6 |
| 2026J | 3 | A | Pass | | 1 | 0.70 → 70 | 1 | 13 |
| 2027B | 1 | A | Pass | | 3 | 0.80 → 80 | 11 | 13 |
| 2027B | 3 | B | Pass | | 4 | 0.75 → 75 | 16 | 13 |

Each row supplies one `studentInfo`, one `studentRegistration` (day 0)
and one `studentVle` (login at hour 167 of the indicated week, one click).
Each populated exam adds one `studentAssessment` (day 7, `is_banked=0`).
Global week 4 becomes week 2 before calculating days 7 and 13.
Student 2 withdraws in week 1 and contributes no second-term rows.
Student 3 switches courses. The empty B offering in 2026J contributes
catalog rows only.

## Publication and failure recovery

A reader must see one complete generation. Seven independent replacements
cannot give that guarantee. Use a dedicated multi-term parent under the
requested output directory. Leave the legacy `oulad/` files untouched.

1. Run all configuration, snapshot, enrollment, mapping, date and key
   checks **before** writing any pipeline output. Use a trusted local
   parent. Use generated child names and fixed CSV basenames. Reject
   symlink or junction redirection and any pointer outside that parent.
   Acquire exclusive publisher access before staging.
2. Create a private temporary directory under the same parent as the
   intended generation. Write all seven files once, flush, close, and
   recheck their headers, counts and references. Rename the directory
   to a fresh immutable generation name. Write and close a temporary
   manifest containing that name and the seven paths relative to it.
3. Publish by replacing just `current.json` under the same parent.
   Readers load it once and use only that generation. Return paths in
   that generation. Keep old generations available to existing readers.
   This costs extra disk space and requires readers to follow the pointer.
4. On any pre-publication failure retain the previous manifest and its
   files, report the error and clean up only unpublished paths owned by
   this attempt. Never delete the old export to retry. A crash can leave
   an unreferenced generation. Under the publisher lock, remove only
   abandoned staging paths or generations known never to have been
   published. Readers can still hold a previous manifest. Retain every
   published generation until a separate retention policy can establish
   that there are no readers left for it.
   The publication boundary covers the OULAD tables only and
   assumes a local filesystem supporting atomic same-volume replacement.
   It provides no guarantee against storage loss.

[The replacement API](https://docs.python.org/3/library/os.html#os.replace)
can fail across filesystems or on non-empty target directories.
[Windows directory replacement](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-movefileexw)
also rules out overwriting an existing directory. A reader holding a
[handle without delete sharing](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew)
can block a rename. Close handles and propagate failure with the prior
pointer intact. A copy-and-delete fallback would lose the publication guarantee.

## Acceptance matrix for the implementation issue

| Case | Required evidence |
| --- | --- |
| Two terms above | Row counts 4 courses, 4 assessments, 20 sites, 5 info, 5 registrations, 4 submissions and 5 visits. Exact keys, days, 20/80 scores and results match the tables. |
| Absent, returning and empty cohorts | Entries only for attended terms, stable student IDs, no invented grades, all planned catalogs present. |
| Short terms and empty courses | Exclude unscheduled and out-of-horizon assessments, keep course and site rows, and reject ambiguous weekly assignments or a missing required outcome before writing. |
| Dates and ownership | Every submission and visit joins to exactly one catalog owner and registration. Check local weeks 1 and last, withdrawal on the last day, unequal lengths and an offset gap. Reject invalid weeks, days and extra owners. |
| Repeat and legacy | Export twice from an unchanged deep snapshot and compare bytes. Keep the seeded one-term fixture byte-identical to the legacy path. |
| Invalid request | Missing, wrong-length, malformed or colliding labels, incomplete provenance, overlapping terms, inconsistent record tags or absent outcomes fail before writes. Compare a pre-existing directory byte for byte and verify an absent target stays absent. |
| Publication failure | Inject failures during writing, verification, renaming and pointer replacement, including a locked manifest on Windows. Concurrent readers see only a complete old or new set. |
| Import and replay | JSON list round-trips as a tuple through configuration and dashboard import/export, including read-only settings. |

After review, first write failing acceptance tests on the new API. Run the
real runner with 200 students, two and four 14-week terms and each of seeds
42, 7 and 123. Use the first two or all four labels from Fall 2026, Spring
2027, Fall 2027 and Spring 2028. For each run independently enumerate every
catalog, enrollment and event from the term snapshots, compare key
multisets and counts with the seven files, and join back every grade,
withdrawal and return. Check identity across all attended terms. Exclude
newly generated UUIDs only when comparing independent simulations. Keep
the one-term guard until the new path passes. Python, security, statistical
and data-schema review and maintainer acceptance precede implementation.

"""Observe one-term mechanics and replay grading on copies of the same evidence."""
from __future__ import annotations

from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
from statistics import mean, pstdev
from unittest.mock import patch

from synthed.pipeline import SynthEdPipeline
from synthed.pipeline_config import PipelineConfig
from synthed.simulation.course_grading import assign_course_outcomes

MODES = ("mixed", "exam_only", "continuous")


def measure(n: int, seed: int, enabled: bool) -> dict:
    pipeline = SynthEdPipeline(config=PipelineConfig(output_dir=None, seed=seed, model_enrollment=enabled))
    engine = pipeline.engine
    advance = engine.baulke.on_post_peer_step
    simulate = engine.run
    counts: Counter[str] = Counter()
    courses_by_id = {c.id: c for c in engine.env.courses or ()}
    first_needs = {}
    first_slots = set()
    peaks = set()
    thresholds = {}
    last_streak: dict[str, int] = {}
    captured = {}

    def observe(ctx):
        state, sid = ctx.state, ctx.student.id
        before = state.dropout_phase
        advance(ctx)
        counts["backward"] += int(state.dropout_phase < before)
        if state.dropout_phase >= 3:
            peaks.add(sid)
        if ctx.week == 1:
            thresholds[sid] = engine.rovai.engagement_floor(ctx.student)
            first_needs[sid] = state.sdt_needs.competence
        courses = [courses_by_id[cid] for cid in state.courses_active]
        due = [c for c in courses if ctx.week in c.assignment_weeks]
        first_slots.update((sid, c.id) for c in due if ctx.week == min(c.assignment_weeks))
        exams = any(ctx.week in (c.midterm_week, c.final_week) for c in courses)
        counts["weeks"] += 1
        counts["empty_weeks"] += int(not due and not exams)
        streak = state.missed_assignments_streak
        counts["large_jumps"] += int(streak - last_streak.get(sid, 0) >= 3)
        last_streak[sid] = streak
        penalty = 0.0
        if streak >= 2 and state.missed_assignment_in(ctx.week):
            penalty = ctx.cfg._MISSED_STREAK_PENALTY * min(streak - 1, ctx.cfg._MISSED_STREAK_CAP)
        counts["penalty"] += penalty
        if not due:
            counts["no_deadline_penalty"] += penalty

    def capture(students):
        result = simulate(students)
        captured["records"], captured["states"], _ = result
        return result

    with patch.object(engine.baulke, "on_post_peer_step", observe), patch.object(engine, "run", capture):
        report = pipeline.run(n_students=n)
    summary = report["simulation_summary"]
    records, states = captured["records"], captured["states"]
    kept = {sid: s for sid, s in states.items() if not s.has_dropped_out}
    assignments = [r for r in records if r.interaction_type == "assignment_submit"]
    scores = [r.quality_score for r in assignments]
    exams = [r.quality_score for r in records if r.interaction_type == "exam"]
    submitters = {r.student_id for r in assignments}
    gpas = [s.cumulative_gpa for s in states.values() if s.gpa_count]
    courses = [(sid, cid) for sid, s in kept.items() for cid in s.course_records]
    sat = [(sid, cid) for sid, cid in courses if cid in kept[sid].final_scores_by_course]
    if counts["weeks"] != sum(len(s.weekly_engagement_history) for s in states.values()):
        raise ValueError("Observer missed an active week")
    result = dict(
        n=n, seed=seed, model_enrollment=enabled, **counts,
        dropout=summary["dropout_rate"], engagement=summary["mean_final_engagement"],
        graded_students=len(gpas), missing_gpa=n-len(gpas),
        gpa_mean=summary["mean_final_gpa"], gpa_sd=summary["std_final_gpa"],
        gpa_min=min(gpas), gpa_max=max(gpas), gpa_low=sum(g < 2 for g in gpas),
        gpa_high=sum(g >= 3.5 for g in gpas), assignment_mean=mean(scores),
        assignment_sd=pstdev(scores), assignment_max=max(scores),
        exam_mean=mean(exams), exam_sd=pstdev(exams), exam_max=max(exams),
        high_scores=sum(x >= .9 for x in scores + exams),
        retained=len(kept), final_floor=sum(s.current_engagement == thresholds[sid] for sid, s in kept.items()),
        weekly_floor=sum(x == thresholds[sid] for sid, s in states.items() for x in s.weekly_engagement_history),
        slots=sum(c.assignments_due for s in states.values() for c in s.course_records.values()),
        submitted=len(scores), late=sum(r.metadata["is_late"] for r in assignments),
        first_slots=len(first_slots), first_submitted=sum(
            r.week == min(courses_by_id[r.course_id].assignment_weeks) for r in assignments),
        no_submission=len(kept.keys() - submitters), reached_three=len(peaks),
        late_phases=sum(s.dropout_phase in (3, 4) for s in kept.values()),
        competence_first=mean(first_needs[sid] for sid in kept),
        competence_last=mean(s.sdt_needs.competence for s in kept.values()),
        courses=len(courses), sat=len(sat),
    )
    for mode in MODES:
        copies = {sid: replace(s) for sid, s in kept.items()}
        assign_course_outcomes(copies, replace(engine.grading_config, assessment_mode=mode))
        result[mode] = {
            prefix + label.lower(): sum(copies[sid].course_outcomes[cid].outcome == label for sid, cid in cohort)
            for prefix, cohort in [("", courses), ("sat_", sat)]
            for label in ("Fail", "Pass", "Distinction")
        }
    return result


if __name__ == "__main__":
    rows = [measure(n, seed, enabled) for n in (200, 1000)
            for enabled in (False, True) for seed in (42, 7, 123)]
    path = Path("docs/measurements/engagement-evidence.json")
    path.write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")

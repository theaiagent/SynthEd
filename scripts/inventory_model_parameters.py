"""Build or check the deterministic source register without importing model code."""
from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTER = Path("docs/measurements/parameter-provenance.json")
# Date of the source review, independent of when this generator is run.
REVIEWED = "2026-12-28"
ATA = "https://ataaof.edu.tr/storage/legacy/file/bagil_degerlendirme_sistemi_uygulama_esaslari.pdf"
BOZOK = "https://bozok.edu.tr/Dosya/1f7fafa1-3.pdf"
OULAD = "https://research.stem.open.ac.uk/ouanalyse/open-dataset-more/"
GONZALEZ = "10.1371/journal.pone.0327643"

# Documentation cross-check, independent of the implementation's cutoff table.
# Each tuple reproduces a lower class mean, CC and AA from ATA Table 1.
_CUTOFFS = (
    (80, 37, 57), (70, 39, 59), (62.5, 41, 61), (57.5, 43, 63),
    (52.5, 45, 65), (47.5, 47, 67), (42.5, 49, 69), (0, 51, 71),
)
_CONTEXT = {
    "academic_exhaustion": f"Gonzalez et al. (doi:{GONZALEZ}) studied intention. No weekly coefficient follows.",
    "institutional": "Institutional scale chosen for simulation. See the Gonzalez claim on intention.",
    "moore_td": "Moore (1993), p. 3 of the linked copy, motivates the constructs only.",
    "bean_metzner": "Bean and Metzner motivate environmental pressures. Shock risks and durations are assumptions.",
    "baulke": "Bäulke et al. motivate phases. Transition and recovery thresholds are assumed.",
    "sdt_motivation": "Self-determination theory motivates the needs. Their numerical effects are assumed.",
    "kember": "Kember motivates cost-benefit evaluation. Its weights and timing are assumed.",
    "tinto": "Tinto motivates integration. Its weights and bounds are assumed.",
    "semester": "Retention and recovery across terms are modeling assumptions.",
    "grading": "The grade transformation, floor and outcome mapping are modeling choices.",
    "enrollment": "The return and removal rules are assumptions. No legal or population estimate is implied.",
    "population_moments": "Parameters reproduce a historical model distribution. No empirical population fit.",
    "education": "EducationUSA describes a possible path. The generation constraints and gap scale are assumed.",
}
_OPERATIONAL = {
    "id", "display_id", "seed", "n_students", "n_semesters", "cost_threshold",
    "model_enrollment", "use_llm", "generate_names", "export_oulad", "total_weeks",
    "_min_duration_minutes", "_min_post_length", "_max_sanitized_length", "moment_atol",
    "min_sd_clearance", "_default_cost_threshold_usd", "resamples", "_resamples", "_batch_values",
    "_max_sample_retry_attempts", "_bootstrap_resamples", "_base_rows_per_sample",
    "_progress_reports", "_max_reported_names", "_worker_timeout_s",
    "_max_reported_indices", "_min_backstory_length", "_decay_rel_tol",
    "passed", "seed_independence", "training_seeds_incomplete", "n_failed_trials",
    "interval_scope", "contains_seed_noise", "log_scale", "clamped", "_theory_pairs",
    "_engagement_bin_width", "_gpa_bin_width", "_cent", "_max", "_mean_t_score",
    "_self_cuts", "_self_grid", "_stress_cuts", "_c_nodes", "_c_weights",
    "_weight_tolerance", "_t_score_tolerance", "_cutoff_tolerance",
}


# Raw file hashes and aggregate observations only. Never store individual records.
_MARKS = dict(path="studentAssessment.csv", sha256="fd5320786328d05af841ee7dd4b5871b9dada3b9fe9d6a3642b2f42635510a6e")
_ENROLLMENTS = dict(path="studentInfo.csv", sha256="7e6f3e474a5eee00639d2a414a6c7e928745823c2d2c2563ca1780145f99b0d6")
_PROXY = "All OULAD presentations, 173,739 nonmissing assessment scores, divided by 25."
_REGISTRATIONS = "All OULAD presentations, 32,593 module enrollment rows."
_AGGREGATES = {
    "gpa_mean": 3.03, "gpa_std": 0.75, "dropout_rate": 0.312,
    "gender_distribution/male": 0.55, "gender_distribution/female": 0.45,
}


def check_oulad(directory: Path) -> None:
    """Optional independent check against user-supplied public data."""
    for artifact in (_MARKS, _ENROLLMENTS):
        path = directory / artifact["path"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != artifact["sha256"]:
            raise ValueError(f"Different file bytes for {path.name}. Review provenance first.")
    with (directory / _MARKS["path"]).open(encoding="utf-8-sig", newline="") as f:
        scores = [float(r["score"]) / 25 for r in csv.DictReader(f) if r["score"].strip()]
    with (directory / _ENROLLMENTS["path"]).open(encoding="utf-8-sig", newline="") as f:
        entries = list(csv.DictReader(f))
    if not any(r["imd_band"] == "10-20" for r in entries):
        raise ValueError("Review the recorded deprivation band")
    actual = dict(
        gpa_mean=round(statistics.mean(scores), 2), gpa_std=round(statistics.pstdev(scores), 2),
        dropout_rate=round(sum(r["final_result"] == "Withdrawn" for r in entries) / len(entries), 3),
    )
    for label, code in (("male", "M"), ("female", "F")):
        actual[f"gender_distribution/{label}"] = round(sum(r["gender"] == code for r in entries) / len(entries), 2)
    if actual != _AGGREGATES or len(scores) != 173739 or len(entries) != 32593:
        raise ValueError("Review OULAD aggregates")


def _aggregate(row: dict, name: str) -> None:
    if row["code_value"] != _AGGREGATES[name]:
        raise ValueError(f"Review changed OULAD reference for {row['key']}")
    marks = name.startswith("gpa")
    column = "score" if marks else "final_result" if name == "dropout_rate" else "gender"
    row.update(
        source_type="empirical", source_url=OULAD, doi="10.1038/sdata.2017.171",
        evidence_artifact=_MARKS if marks else _ENROLLMENTS,
        population_context=_PROXY if marks else _REGISTRATIONS,
        locator=f"{'studentAssessment' if marks else 'studentInfo'}.csv, {column}",
        unit="GPA points" if marks else "fraction", status="verified", verified_at=REVIEWED,
        mapping_note=("Assessment proxy only. Does not validate student transcript or prior GPA."
                      if marks else "Module enrollment fraction. Transfer to a synthetic cohort is an assumption."),
    )


def _base_record(key: str, kind: str, value) -> dict:
    return dict(
        key=key, kind=kind, code_value=value, unit=None, role="model",
        source_type="assumption", source_url=None, doi=None, locator=None,
        population_context=None, mapping_note="Modeling assumption. No verified numerical source.",
        evidence_artifact=None, verified_at=None, status="unverified",
    )


def _annotate(row: dict) -> None:
    path, owner, name = row["key"].split("::", 2)
    stem = Path(path).stem
    parts = name.split("/")
    settings = parts
    if parts[0] == "PROFILES":
        settings = parts[2:]
        if settings[0] in {"environment", "persona_config", "institutional_config",
                          "grading_config", "reference_stats"}:
            settings = settings[1:]
    elif parts[0] == "_default_courses":
        settings = parts[2:]
    elif parts[0] == "SOBOL_PARAMETER_SPACE":
        row.update(role="search range", mapping_note="Assumed screening bounds. No population estimate.")
        return
    elif parts[0] == "_LIFE_EVENTS":
        row.update(role="backstory", unit="relative weight",
                   mapping_note="Assumed narrative sampling weight. Separate from withdrawal reasons.")
        return
    field = settings[0].lower()
    if owner == "ReferenceStatistics" or "reference_stats" in parts:
        row["role"] = "reference"
        if field in {"age_mean", "age_std"}:
            row.update(unit="years", mapping_note="Descriptive legacy reference. OULAD reports age bands.")
        elif field.startswith("prior_gpa_"):
            row.update(unit="GPA points", mapping_note="Generator consistency reference inherited from PersonaConfig.")
        reference = "/".join(settings)
        if reference in _AGGREGATES:
            _aggregate(row, reference)
            return
    elif field == "gender_distribution" and owner == "PersonaConfig":
        row["mapping_note"] = ("Initialized from rounded OULAD studentInfo.gender shares in 6944382. "
                               "Transferring these registration shares to individual people is assumed.")
    if stem in _CONTEXT:
        row["mapping_note"] = _CONTEXT[stem]
    if stem == "oulad_validator" and field.endswith("_tolerance"):
        row.update(role="validation tolerance",
                   unit="absolute fraction" if field == "_dropout_rate_tolerance" else "relative error",
                   mapping_note="Assumed acceptance margin. The OULAD observations do not specify a tolerance.")
        return
    if (row["kind"] == "enum" or field in _OPERATIONAL or field.endswith(("_order", "_seeds", "_id"))
            or parts[-1] == "seed" or stem == "report_contract"):
        row.update(role="operational", source_type="operational", status="verified",
                   verified_at=REVIEWED, locator=f"{owner}::{name}", evidence_artifact=path,
                   mapping_note="Execution or representation setting. Verified against source only.")
    elif field == "_min_t_score_n":
        if row["code_value"] != 30:
            raise ValueError(f"Review the published class size for {row['key']}")
        row.update(role="grading rule", unit="participants", source_type="operational", source_url=ATA,
                   locator="p. 2, Article 6(1)(a), before Table 1",
                   population_context="Atatürk University Open Education Faculty",
                   mapping_note="Published minimum for this table. The model only warns for smaller groups.",
                   verified_at=REVIEWED, status="verified")
    elif field == "unavoidable_withdrawal_rate" or owner == "UnavoidableWithdrawal":
        row.update(unit="probability per semester" if field == "unavoidable_withdrawal_rate"
                   else "conditional probability given forced withdrawal",
                   mapping_note="Assumption. The Illinois and IGNOU surveys cover self-reported departures, "
                                "without the required forced-event denominator.")
    elif field == "_default_relative_cutoffs":
        i, j = map(int, parts[1:])
        if row["code_value"] != _CUTOFFS[i][j]:
            raise ValueError(f"Review published cutoff for {row['key']}")
        row.update(role="grading rule", source_type="operational", source_url=ATA,
                   unit="class mean points" if j == 0 else "T-score points",
                   locator=f"p. 2 Table 1, row {i + 1}, {('lower mean', 'CC', 'AA')[j]}",
                   population_context="Atatürk University Open Education Faculty, at least 30 participants.",
                   mapping_note="Published grading rule. Applying it to smaller classes and mapped outcomes is assumed.",
                   verified_at=REVIEWED, status="verified")
    if field in {"unavoidable_withdrawal_rate", "_event_weights"}:
        return
    if owner == "SemesterCarryOverConfig":
        row["unit"] = {
            "dropout_phase_regression": "phase steps",
            "engagement_recovery_cap": "unit interval",
            "engagement_recovery": "absolute change on unit interval",
            "network_link_decay": "absolute change on unit interval",
            "cost_benefit_recovery": "absolute change on unit interval",
        }.get(field, "fraction")
    elif field in {"removal_after", "n_semesters", "consecutive_misses"}:
        row["unit"] = "semesters"
    elif field in {"midterm_week", "final_week"}:
        row["unit"] = "week index"
    elif field in {"_forum_read_exp_mean", "_min_duration_minutes"} or "_duration_" in field:
        row["unit"] = "minutes"
    elif field == "weekly_workload_hours":
        row["unit"] = "hours per week"
    elif field == "n_students":
        row["unit"] = "students"
    elif field in {"expected_dropout_range", "dropout_range"}:
        row["unit"] = "fraction"
    elif field == "weight":
        row["unit"] = "relative weight"
    elif field in {"_shock_min_duration", "_shock_max_duration", "total_weeks", "assignment_weeks"}:
        row["unit"] = "weeks"
    elif field == "_shock_base_prob":
        row["unit"] = "weekly base probability"
    elif field in {"age", "age_range", "_min_age", "_min_completion_age", "_gap_scale_years"}:
        row["unit"] = "years"
    elif field in {"prior_gpa", "prior_gpa_std", "prior_gpa_mean", "_gpa_scale", "_prior_gpa_scale"}:
        row["unit"] = "GPA points"
    elif field in {"dropout_base_rate", "_calibrated_dropout_base_rate"}:
        row["mapping_note"] = "Historical scaling anchor. No original fit data, target and split verified."
    elif field.endswith(("_rate", "_distribution", "_weight", "_prob")):
        row["unit"] = "fraction"
    elif field.endswith(("_items", "_count")):
        row["unit"] = "count"
    elif stem == "institutional" or "institutional_config" in parts or field in {"grade_floor", "return_threshold"}:
        row["unit"] = "unit interval"


def _check_grid(archive: dict, current: bool, axis: str, levels) -> None:
    """Both generations record runs. Only the newer one records checkpoint metadata."""
    seeds, runs, size = archive["seeds"], archive["runs"], archive["n_students"]
    expected = {(level, seed) for level in levels for seed in seeds}
    if (archive["config"].get("model_enrollment", False) is not current
            or type(size) is not int or size <= 0 or archive.get("error")
            or any(type(s) is not int or s < 0 for s in seeds)
            or not expected or len(expected) != len(levels) * len(seeds)
            or len(runs) != len(expected) or {(r[axis], r["seed"]) for r in runs} != expected
            or any(r.get("n_students", None if current else size) != size for r in runs)):
        raise ValueError(f"Inconsistent {axis} measurement grid or enrollment policy")
    if current or "complete" in archive:
        if (archive.get("complete") is not True or archive.get("completed_runs") != len(runs)
                or archive.get("expected_runs") != len(runs)):
            raise ValueError(f"Incomplete {axis} measurement")
    if current:
        for run in runs:
            for term in run["semesters"]:
                counts = [term.get(k) for k in ("enrolled", "withdrawn", "not_registered", "removed")]
                rate = term.get("dropout_rate")
                if (any(type(c) is not int or c < 0 for c in counts) or sum(counts) != size
                        or type(term.get("dropouts")) is not int or term["dropouts"] != size - counts[0]
                        or type(rate) not in (int, float) or rate != term["dropouts"] / size):
                    raise ValueError(f"Inconsistent enrollment counts in {axis} run for seed {run['seed']}")


def _check_provenance(curve: dict, holdout: dict, current: bool) -> None:
    """Check the original manifests without importing the simulation or calibration scripts."""
    shared: tuple[str, ...] = ("source_sha256", "python", "dependencies", "resolved_carry_over", "n_students")
    if current:
        shared += ("model_sha256",)
    if any(not curve.get(k) or curve[k] != holdout.get(k) for k in shared):
        raise ValueError("Curve and holdout provenance disagree")
    sources = curve["source_sha256"]
    if any(not isinstance(d, str) or len(d) != 64 or set(d) - set("0123456789abcdef") for d in sources.values()):
        raise ValueError("Invalid source digest")
    # Holdouts set a target and run each horizon independently of the full fit.
    config = {**curve["config"], "n_semesters": holdout["config"]["n_semesters"],
              "target_dropout_range": holdout["target_range"]}
    if config != holdout["config"]:
        raise ValueError("Incompatible measurement configurations")
    horizon = curve["config"]["n_semesters"]
    for run in curve["runs"]:
        if [t["semester"] for t in run["semesters"]] != list(range(1, horizon + 1)):
            raise ValueError("Incomplete training horizon")
    if current:
        runtime = {k: curve[k] for k in ("python", "dependencies")}
        for archive in (curve, holdout):
            family = {**sources, "synthed/calibration.py": archive["calibration_without_table_sha256"]}
            for field, values in (("source_manifest_sha256", sources), ("model_sha256", family),
                                  ("dependency_sha256", runtime)):
                if hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest() != archive.get(field):
                    raise ValueError(f"Inconsistent measurement fingerprint {field}")
    _check_grid(curve, current, "base_rate", curve["base_rates"])
    _check_grid(holdout, current, "n_semesters", (1, 2, 4))
    target = holdout["target_range"]
    if target != holdout["config"]["target_dropout_range"] or not 0 <= target[0] <= target[1] <= 1:
        raise ValueError("Inconsistent holdout target")
    for run in holdout["runs"]:
        result = run["dropout_targeting"]
        rate = result["actual_dropout_rate"]
        if (result["target_range"] != target or result["n_semesters"] != run["n_semesters"]
                or not 0 <= rate <= 1 or result["target_achieved"] is not (target[0] <= rate <= target[1])
                or current and ([t["semester"] for t in run["semesters"]] != list(range(1, run["n_semesters"] + 1))
                                or run["semesters"][-1]["dropouts"] / holdout["n_students"] != rate)):
            raise ValueError("Inconsistent holdout result")


def _point(root: Path, key: str, node: ast.Call, data: dict) -> dict:
    """Require exact agreement with raw cohort counts, without a fitting tolerance."""
    names = ["n_semesters", "dropout_base_rate", "observed_dropout_rate", "n_students", "seed_count"]
    args = dict(zip(names, node.args))
    args.update({kw.arg: kw.value for kw in node.keywords if kw.arg is not None})
    if set(args) != set(names) or len(node.args) + len(node.keywords) != len(names):
        raise ValueError(f"Unknown calibration point format for {key}")
    try:
        values = {k: ast.literal_eval(args[k]) for k in names}
    except ValueError:
        return dict(_base_record(key, "table_point", None), expression=ast.unparse(node))
    row = _base_record(key, "table_point", values)
    if not data:
        directory = Path("docs/measurements")
        current = "::LEGACY_CALIBRATION_DATA/" not in key
        if not current:
            directory /= "legacy"
        path = directory / "dropout-horizons.json"
        text = (root / path).read_text(encoding="utf-8")
        holdout_path = path.with_name("dropout-targeting-holdout.json")
        holdout_text = (root / holdout_path).read_text(encoding="utf-8")
        holdout = json.loads(holdout_text)
        curve = json.loads(text)
        digest = hashlib.sha256(text.encode()).hexdigest()
        if (digest != holdout["curve_sha256"] or path.name != holdout["curve_evidence"]
                or set(curve["seeds"]) & set(holdout["seeds"])):
            raise ValueError("Curve and holdout provenance disagree")
        _check_provenance(curve, holdout, current)
        data.update(curve=curve, current=current, evidence=dict(
            path=path.as_posix(), sha256=digest,
            holdout_path=holdout_path.as_posix(), holdout_sha256=hashlib.sha256(holdout_text.encode()).hexdigest(),
            target_range=holdout["target_range"],
            target="current dropout by horizon" if current else "cumulative dropout by horizon",
            fit_seeds=curve["seeds"], holdout_seeds=holdout["seeds"],
        ))
    n, base, observed, size, count = (values[name] for name in names)
    curve = data["curve"]
    runs = [r for r in curve["runs"] if r["base_rate"] == base]
    if (type(n) is not int or n <= 0 or type(count) is not int or type(size) is not int
            or size != curve["n_students"] or len(runs) != count
            or sorted(r["seed"] for r in runs) != sorted(curve["seeds"])):
        raise ValueError(f"Inconsistent sample for {key}")
    total = 0
    for run in runs:
        terms = run["semesters"][:n]
        if len(terms) != n:
            raise ValueError(f"Inconsistent horizon for {key}")
        if data["current"]:
            total += terms[-1]["dropouts"]
        else:
            counts = [t.get("dropped") for t in terms]
            if any(type(c) is not int or c < 0 for c in counts) or sum(counts) > size:
                raise ValueError(f"Missing or invalid cumulative dropout for {key}")
            total += sum(counts)
    if total / (size * count) != observed:
        raise ValueError(f"Dropout measurement mismatch for {key}")
    row.update(source_type="calibrated", role="targeting curve",
               unit="current fraction" if data["current"] else "cumulative fraction",
               locator=f"runs with base rate {base} through semester {n}",
               population_context=f"{size} simulated entrants per seed",
               mapping_note="Recomputed from archived counts. No empirical attrition estimate.",
               evidence_artifact=data["evidence"], verified_at=REVIEWED, status="verified")
    return row


def _token(value) -> str:
    return str(value).replace("~", "~0").replace("/", "~1")


def _named_entries(name: str, node: ast.Tuple | ast.List):
    """Identify entries by course, event or parameter, independent of their order."""
    constructor, identifier = {
        "_default_courses": ("Course", "id"),
        "_LIFE_EVENTS": ("LifeEvent", "label"),
        "SOBOL_PARAMETER_SPACE": ("SobolParameter", "name"),
    }[name]
    for item in node.elts:
        if not isinstance(item, ast.Call) or getattr(item.func, "id", None) != constructor:
            raise ValueError(f"Review the structure of {name}")
        fields = {kw.arg: kw.value for kw in item.keywords}
        if constructor == "SobolParameter" and item.args:
            fields["name"] = item.args[0]
            if isinstance(item.args[1], ast.Starred):
                fields["bounds"] = item.args[1].value
            else:
                fields["lower"], fields["upper"] = item.args[1:3]
        elif item.args:
            raise ValueError(f"Unexpected positional fields in {name}")
        key = _token(ast.literal_eval(fields.pop(identifier)))
        for field, value in fields.items():
            yield from _leaves(f"{name}/{key}/{field}", value)


def _leaves(name: str, node: ast.expr):
    """Expand numeric table entries with escaped JSON pointer segments."""
    if isinstance(node, ast.Dict) and all(isinstance(k, ast.Constant) for k in node.keys):
        for key, value in zip(node.keys, node.values):
            if not isinstance(key, ast.Constant):
                raise ValueError(f"Non-literal key in {name}")
            yield from _leaves(f"{name}/{_token(key.value)}", value)
    elif name in {"_default_courses", "_LIFE_EVENTS", "SOBOL_PARAMETER_SPACE"}:
        if not isinstance(node, (ast.Tuple, ast.List)):
            raise ValueError(f"Review the structure of {name}")
        yield from _named_entries(name, node)
    elif isinstance(node, (ast.Tuple, ast.List)):
        for i, item in enumerate(node.elts):
            yield from _leaves(f"{name}/{i}", item)
    elif isinstance(node, ast.Call) and name.startswith("PROFILES/") and node.keywords:
        for kw in node.keywords:
            yield from _leaves(f"{name}/{kw.arg}", kw.value)
    elif isinstance(node, ast.Call) and getattr(node.func, "id", None) == "field":
        for arg in node.keywords:
            if arg.arg == "default":
                yield from _leaves(name, arg.value)
            elif arg.arg == "default_factory" and isinstance(arg.value, ast.Lambda):
                yield from _leaves(name, arg.value.body)
    else:
        try:
            value = ast.literal_eval(node)
        except ValueError:
            yield name, None, ast.unparse(node)
        else:
            if type(value) in {int, float, bool}:
                yield name, value, None


def _assignments(tree: ast.Module):
    blocks: list[ast.Module | ast.ClassDef] = [tree]
    blocks.extend(x for x in tree.body if isinstance(x, ast.ClassDef))
    for block in blocks:
        owner = block.name if isinstance(block, ast.ClassDef) else "module"
        enum = isinstance(block, ast.ClassDef) and any(
            ast.unparse(base).split(".")[-1] in {"Enum", "IntEnum", "IntFlag"} for base in block.bases
        )
        dataclass = isinstance(block, ast.ClassDef) and any(
            ast.unparse(d).split("(")[0].split(".")[-1] == "dataclass" for d in block.decorator_list
        )
        for stmt in block.body:
            if owner == "ODLEnvironment" and isinstance(stmt, ast.FunctionDef) and stmt.name == "_default_courses":
                returns = [s for s in stmt.body if isinstance(s, ast.Return)]
                if len(returns) != 1:
                    raise ValueError("Review the course defaults")
                yield owner, "config_default", stmt.name, returns[0].value
                continue
            if isinstance(stmt, ast.Assign):
                targets = stmt.targets
            elif isinstance(stmt, ast.AnnAssign):
                targets = [stmt.target]
            else:
                continue
            for target in targets:
                if isinstance(target, ast.Tuple) and stmt.value is not None:
                    for i, part in enumerate(target.elts):
                        if isinstance(part, ast.Name) and part.id.isupper():
                            item = ast.Subscript(value=stmt.value, slice=ast.Constant(value=i), ctx=ast.Load())
                            yield owner, "module_constant" if owner == "module" else "class_constant", part.id, item
                    continue
                if not isinstance(target, ast.Name) or stmt.value is None:
                    continue
                name = target.id
                if name in ("CALIBRATION_DATA", "LEGACY_CALIBRATION_DATA"):
                    kind = "table_point"
                elif enum:
                    kind = "enum"
                elif dataclass and isinstance(stmt, ast.AnnAssign) and not ast.unparse(stmt.annotation).startswith("ClassVar"):
                    kind = "config_default" if owner.endswith("Config") or owner in {
                        "Course", "ODLEnvironment", "ReferenceStatistics", "BenchmarkProfile",
                    } else "state_default"
                elif name.isupper() and owner != "module":
                    kind = "class_constant"
                elif name.isupper() and (isinstance(stmt.value, (ast.BinOp, ast.Attribute, ast.Name))
                                         or name == "MIN_SD_CLEARANCE" or any(
                        isinstance(x, ast.Constant) and type(x.value) in {int, float}
                        for x in ast.walk(stmt.value))):
                    kind = "module_constant"
                else:
                    continue
                yield owner, kind, name, stmt.value


def collect_parameters(root: Path) -> list[dict]:
    """Parse the package below a checkout, or a standalone sample tree."""
    package = root / "synthed"
    paths = package if package.is_dir() else root
    result = {}
    data: dict[str, dict] = {}
    for file in sorted(paths.rglob("*.py")):
        path = file.relative_to(root).as_posix()
        if package.is_dir() and file.relative_to(package).parts[0] in {
            "dashboard", "data_output", "report", "utils", "doc_facts.py",
        }:
            continue
        tree = ast.parse(file.read_text(encoding="utf-8"), filename=str(file))
        for owner, kind, name, node in _assignments(tree):
            prefix = f"{path}::{owner}::"
            if kind == "table_point":
                if not isinstance(node, (ast.Tuple, ast.List)):
                    raise ValueError(f"Review table format in {path}")
                for i, item in enumerate(node.elts):
                    if not isinstance(item, ast.Call):
                        raise ValueError(f"Review calibration point {i}")
                    key = f"{prefix}{name}/{i}"
                    if key in result:
                        raise ValueError(f"Duplicate key {key}")
                    result[key] = _point(root, key, item, data.setdefault(prefix + name, {}))
                continue
            for leaf, value, expression in _leaves(name, node):
                key = prefix + leaf
                if key in result:
                    raise ValueError(f"Duplicate key {key}")
                row = _base_record(key, kind, value)
                if expression is not None:
                    row["expression"] = expression
                _annotate(row)
                result[key] = row
    return [result[k] for k in sorted(result)]


def _claims(root: Path) -> list[dict]:
    """Record reviewed literature/proxy statements separately from code parameters."""
    files = {name: " ".join((root / name).read_text(encoding="utf-8").split())
             for name in ("docs/THEORY.md", "docs/GUIDE.md", "docs/PARAMETER_PROVENANCE.md")}
    rows = []
    theory, guide, register = files
    policy = "Institutional rule. Applying letter grades to synthetic outcomes is an assumption."

    def claim(file, name, excerpt, corrected, unit, context, locator, url, limit, *,
              doi=None, kind="empirical", verified=True, artifact=None):
        if files[file].count(excerpt) != 1:
            raise ValueError(f"Review the wording of {file} claim {name}")
        row = _base_record(f"{file}::claim::{name}", "claim", None)
        row.update(file=file, current_text=excerpt, proposed_text=corrected, unit=unit, role="claim",
                   population_context=context, locator=locator, source_url=url, doi=doi, source_type=kind,
                   status="verified" if verified else "unverified", verified_at=REVIEWED if verified else None,
                   mapping_note=limit, causal_limit=limit, evidence_artifact=artifact)
        rows.append(row)

    sample = "Portuguese university students, cross-sectional survey"
    limit = "Association with stated intention. No causal estimate or weekly transition weights."
    for name, text, scope, unit, locator in (
        ("sample", "1,402 Portuguese university students", "Survey of 1,402 students in Portugal.",
         "students", "Methods, participants"),
        ("intention", "**51% of variance in dropout intention**",
         "The fitted model accounted for 51% of variation in intention in this sample.",
         "percent of variance", "Results, model description before Table 2"),
        ("exhaustion", "academic exhaustion as the strongest predictor",
         "Academic exhaustion ranked first for stated dropout intention in the fitted model.",
         "relative predictor rank", "Discussion, academic exhaustion"),
    ):
        claim(theory, name, text, scope, unit, sample, locator, f"https://doi.org/{GONZALEZ}", limit, doi=GONZALEZ)
    claim(theory, "return", "74 of 1,189 returned to the same program in term 3 (6.22%)",
          "74 / 1,189 returned to their original program in term 3, rounded to 6.22%.",
          "fraction among term 2 absentees", "UOC September 2014 entrants absent in term 2",
          "Grau-Valldosera (2019), pp. 93, 133, 137",
          "https://openaccess.uoc.edu/server/api/core/bitstreams/5bf95d97-62f2-402a-a153-c5f563ec5359/content#page=137",
          "Descriptive window only. Other programs and later returns excluded.")
    education = ("https://educationusa.state.gov/educationusa.state.gov/experience-studying-usa/"
                 "us-educational-system/frequently-asked-questions-faqs.html")
    for name, excerpt, corrected, section in (
        ("entry", "entry at 17 or older", "General entry guidance after high school is 17 or older.", "entry age"),
        ("duration", "two- and four-year undergraduate programs",
         "Associate and bachelor programs can take two and four years respectively.", "undergraduate programs"),
    ):
        claim(theory, name, excerpt, corrected, "years", "US education guidance", f"FAQ on {section}",
              education, "Does not establish completion age, attainment shares or a gap distribution.", kind="operational")
    claim(theory, "removal", "added a four-term provision to Article 44(c)",
          "A historical provision concerned four consecutive terms. The paragraph was subsequently amended.",
          "consecutive terms", "Turkish open education", "Law 7243, Article 6",
          "https://www.resmigazete.gov.tr/eskiler/2020/04/20200417-1.htm",
          "Historical wording only. See Law 7592, Article 4. The model threshold is an assumption.",
          kind="operational")
    scipy = "https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats."
    for name, excerpt, corrected, unit, page, where in (
        ("pooling", "each group expects at least five observations",
         "The model uses expected counts only. The rule of thumb refers to observed and expected counts.",
         "counts", "chisquare", "Notes"),
        ("budget", "Draw 9,999 multinomial count vectors", "9,999 is a library default.",
         "resamples", "monte_carlo_test", "signature"),
        ("tail", "(1 + number of simulated distances at least as large as observed)/10,000",
         "The plus-one estimate divides the exceedance count plus one by the simulation count plus one.",
         "tail probability", "goodness_of_fit", "Notes"),
    ):
        claim(theory, name, excerpt, corrected, unit, "Statistical convention", where, scipy + page + ".html",
              "Methodological convention only. Does not validate the population model.", kind="operational")
    for i, (mean, cc, aa) in enumerate(_CUTOFFS):
        claim(guide, f"curve-{i}", f"| {mean} | {cc} | {aa} |",
              f"For a class mean from {mean}, the CC and AA thresholds are {cc} and {aa}.",
              "class mean and T-score points", "Atatürk University Open Education Faculty",
              f"Table 1, row {i + 1}", ATA, policy, kind="operational")
    for name, excerpt, corrected, unit, source, locator in (
        ("class-size-ata", "T-score tables require at least 30", "The first table starts at 30 participants.",
         "students", ATA, "p. 2, before Table 1"),
        ("class-size-bozok", "16 participants, respectively", "The second table starts at 16 participants.",
         "students", BOZOK, "pp. 2–3, Tables 1–2"),
        ("curve-bozok", "The lower class mean boundaries are inclusive in the first table and strict in the second.",
         "Bozok uses the listed CC and AA scores with strict lower class mean boundaries.",
         "class mean and T-score points", BOZOK, "p. 3, Tables 1–2"),
        ("raw-floor", "a raw grade below 35", "Below 35, FF applies.", "points", BOZOK, "p. 2 (2)"),
        ("final", "a final below 50 fails", "A final below 50 implies FF.", "points", BOZOK, "p. 2 (4)"),
        ("high", "a raw grade above 86 gets AA", "Above 86, AA applies under the upper rule.",
         "points", BOZOK, "p. 2 (3)"),
        ("bounds", "grades outside 35-86 do not enter the class statistics", "Outside 35–86, scores are excluded.",
         "points", BOZOK, "p. 2 (2)–(3)"),
        ("absolute", "a class mean of 86 or more is graded absolutely", "From a mean of 86, Table 3 applies.",
         "points", BOZOK, "p. 2 (5)"),
    ):
        claim(guide, name, excerpt, corrected, unit, "Open Education Faculty" if source == ATA else "Yozgat Bozok",
              locator, source, policy, kind="operational")
    for file, name, excerpt, assessment in (
        (theory, "mean", "3.03 remains the calibration target", "3.03 is a rescaled assessment mean."),
        (theory, "sd", "0.75 describes individual OULAD assessment scores", "0.75 is a rescaled assessment SD."),
        (guide, "sd", "stored SD of 0.75", "0.75 is a rescaled assessment SD."),
        (guide, "legacy-mean", "stored reference `gpa_mean` 3.03", "3.03 is the historical assessment mean on a 4-point scale."),
        (guide, "legacy-sd", "`gpa_std` 0.75 (`ReferenceStatistics`)", "0.75 is the historical assessment SD on a 4-point scale."),
    ):
        claim(file, name, excerpt, assessment, "GPA points", _PROXY, "studentAssessment.csv, score",
              OULAD, "No student-level GPA spread follows.", doi="10.1038/sdata.2017.171", artifact=_MARKS)
    claim(guide, "score", "OULAD reads a score below 40 as a fail", "OULAD marks scores below 40 as Fail.",
          "assessment points", "OULAD assessments", "studentAssessment.csv, score", OULAD,
          "An assessment convention. Synthetic outcomes use the configured grading policy.",
          doi="10.1038/sdata.2017.171", kind="operational")
    claim(guide, "band", "where OULAD writes `10-20`", "The student records use the exact label 10-20.",
          "deprivation band label", _REGISTRATIONS, "studentInfo.csv, imd_band", OULAD,
          "A recorded label only. The mapping from simulated socioeconomic status is assumed.",
          doi="10.1038/sdata.2017.171", artifact=_ENROLLMENTS)
    for name, excerpt, label in (
        ("age-mean", "values (28 and 8) load quietly", "Default mean 28"),
        ("age-sd", "values (28 and 8) load quietly", "Default SD 8"),
        ("benchmark-mean", "benchmark mean of 30", "Benchmark mean 30"),
        ("benchmark-sd", "benchmark mean of 30 and SD of 10", "Benchmark SD 10"),
    ):
        claim(guide, name, excerpt, f"{label} is a descriptive assumption.",
              "years", None, None, None, "No exact-age sample identified. OULAD uses age bands.",
              kind="assumption", verified=False)
    claim(register, "illinois", "10 of the 28 leavers responded", "Survey participation among leavers was 10/28.",
          "respondents", "HRE Online graduate students at the University of Illinois",
          "Table 2, p. 109, and IV.C, pp. 114–115",
          "https://distantreader.org/stacks/journals-ojs/olj/olj-1814.pdf",
          "Self-reports, some with multiple reasons. No forced-event denominator.", doi="10.24059/olj.v8i4.1814")
    claim(register, "ignou", "68 respondents", "A postal survey covered 68 non-completers.",
          "respondents", "IGNOU BSc non-completers", "Survey Method, p. 5, and Personal Reasons, p. 7, before Table 2",
          "https://www.erudit.org/en/journals/irrodl/2006-v7-n3-irrodl05552/1072110ar.pdf#page=6",
          "Respondents could report multiple reasons. No semester hazard follows.", doi="10.19173/irrodl.v7i3.291")
    return sorted(rows, key=lambda x: x["key"])


def build_inventory(root: Path) -> dict:
    parameters = collect_parameters(root)
    claims = _claims(root)
    summary = {
        "parameters": len(parameters), "claims": len(claims),
        "theory_class_constants": sum("/theories/" in r["key"] and r["kind"] == "class_constant"
                                      for r in parameters),
        "unverified_parameters": sum(r["status"] == "unverified" for r in parameters),
        "unverified_claims": sum(r["status"] == "unverified" for r in claims),
    }
    return dict(summary=summary, parameters=parameters, claims=claims)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail on stale records without writing files")
    parser.add_argument("--oulad-dir", type=Path, help="Also verify the optional public data aggregates")
    args = parser.parse_args()
    if args.oulad_dir:
        check_oulad(args.oulad_dir)
    text = json.dumps(build_inventory(ROOT), indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    path = ROOT / REGISTER
    if args.check:
        if path.read_text(encoding="utf-8") != text:
            raise SystemExit(f"Stale inventory. Run python {Path(__file__).relative_to(ROOT)}")
    else:
        path.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()

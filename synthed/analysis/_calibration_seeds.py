"""Plan simulator cohorts before screening, selection or validation."""

from dataclasses import dataclass
from itertools import count, islice

from ._seeds import checked_seeds


@dataclass(frozen=True)
class CalibrationSeedPlan:
    """The simulator seeds for one screen and all its optimizer runs."""

    sobol_seeds: tuple[int, ...]
    optimizer_seeds: tuple[int, ...]
    training_seeds: tuple[int, ...]
    reevaluation_seeds: tuple[int, ...]
    validation_seeds: tuple[int, ...]
    benchmark_seeds: tuple[int, ...]


def validate_optimizer_seed(seed: int) -> int:
    """Validate the optimizer's 32-bit random state before an expensive screen."""
    (value,) = checked_seeds((seed,), "optimizer seed")
    if value >= 2**32:
        raise ValueError("The optimizer seed must be an unsigned 32-bit integer")
    return value


def seed_union(*groups: tuple[int, ...]) -> tuple[int, ...]:
    """Preserve first occurrence when stages share seeds within training."""
    return tuple(dict.fromkeys(seed for group in groups for seed in group))


def require_disjoint(seeds: tuple[int, ...], other: tuple[int, ...], name: str, other_name: str) -> None:
    overlap = sorted(set(seeds).intersection(other))
    if overlap:
        from .oulad_validator import SeedOverlapError

        raise SeedOverlapError(f"{name} overlap {other_name} at {overlap}")


def stage_seeds(
    requested: tuple[int, ...] | None, name: str, *, excluded: tuple[int, ...], size: int,
) -> tuple[int, ...]:
    """Take the first unused simulator seeds or check the exact requested list."""
    if requested is None:
        used = set(excluded)
        return tuple(islice((seed for seed in count() if seed not in used), size))
    seeds = checked_seeds(requested, name)
    require_disjoint(seeds, excluded, name, "reserved simulator seeds")
    return seeds


def calibration_seed_plan(
    *,
    sobol_seeds: tuple[int, ...],
    optimizer_seeds: tuple[int, ...],
    benchmark_seeds: tuple[int, ...],
    quick: bool = False,
    reevaluation_seeds: tuple[int, ...] | None = None,
    validation_seeds: tuple[int, ...] | None = None,
) -> CalibrationSeedPlan:
    """Reserve benchmark cohorts and separate the CLI's two holdout stages.

    The Sobol design seed never generates a cohort. Only simulator seeds
    enter the training union. Keep three selection and ten validation
    replicates by default. Quick mode skips selection.
    """
    sobol = checked_seeds(sobol_seeds, "sobol_seeds")
    optimizers = checked_seeds(optimizer_seeds, "optimizer_seeds")
    for seed in optimizers:
        validate_optimizer_seed(seed)
    benchmark = checked_seeds(benchmark_seeds, "benchmark_seeds")
    training = seed_union(sobol, optimizers)
    require_disjoint(training, benchmark, "training_seeds", "benchmark_seeds")
    if quick and reevaluation_seeds is not None:
        raise ValueError("Cannot specify reevaluation_seeds in quick mode")
    reserved = training + benchmark
    # Reserve a supplied validation list first so a default selection cohort
    # cannot consume one of its seeds when the training plan changes.
    if validation_seeds is not None:
        validation_seeds = stage_seeds(validation_seeds, "validation_seeds", excluded=reserved, size=10)
        reserved += validation_seeds
    selected = () if quick else stage_seeds(
        reevaluation_seeds, "reevaluation_seeds", excluded=reserved, size=3,
    )
    if validation_seeds is None:
        validation_seeds = stage_seeds(None, "validation_seeds", excluded=reserved + selected, size=10)
    return CalibrationSeedPlan(sobol, optimizers, training, selected, validation_seeds, benchmark)

"""Paired cross-seed Sobol indices for the conditional mean simulator response."""

from dataclasses import dataclass
from itertools import combinations

import numpy as np


# Same paired percentile bootstrap as the screening comparison for #219.
_RESAMPLES = 10_000
# Limit each batch of resampled A/B values to about 8 MiB of float64.
_BATCH_VALUES = 1 << 20


@dataclass(frozen=True)
class CrossIndices:
    """The *_conf fields are half the width of the conditional 95% percentile interval.

    The interval can be asymmetric. Use st_low and st_high for tests against zero.
    """

    s1: np.ndarray
    st: np.ndarray
    s1_conf: np.ndarray
    st_conf: np.ndarray
    st_low: np.ndarray
    st_high: np.ndarray


def _pair_products(values: np.ndarray) -> np.ndarray:
    """Sum over unordered pairs of distinct simulator seeds."""
    total = np.zeros_like(values[0])
    for left, right in combinations(values, 2):
        total += left * right
    return total


def _covariance(base: np.ndarray, stage: str) -> np.ndarray:
    """Sum population covariances over seed pairs, centring each seed on its own A/B mean."""
    # Removing a common offset first makes constant resamples exactly zero.
    centered = base - base[..., :1, :1]
    centered -= centered.mean(axis=(-2, -1), keepdims=True)
    covariance = _pair_products(centered).mean(axis=(-2, -1))
    if not np.all(np.isfinite(covariance) & (covariance > 0)):
        raise ValueError(f"{stage} cross-seed covariance must be finite and positive")
    return covariance


def _bootstrap(base: np.ndarray, products: np.ndarray, seed: int) -> np.ndarray:
    """Resample whole Saltelli blocks, keeping every seed and hybrid aligned."""
    rng = np.random.default_rng(seed)
    n = base.shape[1]
    batch = max(1, _BATCH_VALUES // base.size)
    draws = np.empty((_RESAMPLES, products.shape[1]))
    for start in range(0, _RESAMPLES, batch):
        target = draws[start:start + batch]
        rows = rng.integers(n, size=(len(target), n))
        cov = _covariance(base[:, rows], "bootstrap")
        # Multiplicities avoid materialising every hybrid in every resample.
        rows += np.arange(len(target))[:, None] * n
        counts = np.bincount(rows.ravel(), minlength=rows.size).reshape(rows.shape)
        target[:] = (counts @ products) / n / cov[:, None]
    return np.percentile(draws, [2.5, 97.5], axis=0)


def cross_indices(values: np.ndarray, *, seed: int) -> CrossIndices:
    """Estimate S1 and ST from aligned (seeds, blocks, A/AB_1/.../AB_D/B) outputs.

    For ST use half the cross-seed product of A - AB differences. For S1
    use the Jansen complement, one minus the analogous index for B - AB.
    Divide sums of paired numerators by the sum of paired A/B covariances.
    Intervals are conditional on the supplied design and simulator seeds.
    """
    values = np.asarray(values, dtype=float)
    if values.ndim != 3 or not values.shape[1] or values.shape[2] < 3:
        raise ValueError("Expected complete Saltelli blocks per seed")
    if len(values) < 2:
        raise ValueError("Cross estimation requires at least two simulator seeds")
    if not np.isfinite(values).all():
        raise ValueError("Cross estimation requires finite outputs")
    base = values[:, :, [0, -1]]
    hybrids = values[:, :, 1:-1]
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            cov = _covariance(base, "sample")
            products = 0.5 * np.concatenate([
                _pair_products(values[:, :, :1] - hybrids),
                _pair_products(values[:, :, -1:] - hybrids),
            ], axis=1)
            st, complement = np.split(products.mean(axis=0) / cov, 2)
            low, high = _bootstrap(base, products, seed)
            st_conf, s1_conf = np.split((high - low) / 2, 2)
    except FloatingPointError as exc:
        raise ValueError("Non-finite cross-seed calculation") from exc
    return CrossIndices(
        s1=1 - complement, st=st, s1_conf=s1_conf, st_conf=st_conf,
        st_low=low[:len(st)], st_high=high[:len(st)],
    )

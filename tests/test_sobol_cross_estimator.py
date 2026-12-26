"""Exact reference functions and resampling checks for the cross-seed screen."""

from itertools import product

import numpy as np
import pytest

from synthed.analysis._sobol_cross import cross_indices


def _factorial_design(repeats=1):
    """All equally probable A and B pairs for independent fair signs x and y."""
    return np.array([
        [(x, y), (u, y), (x, v), (u, v)]
        for x, y, u, v in product((-1, 1), repeat=4)
    ] * repeats)


def test_known_main_effects_and_interaction():
    # For f(x,y) = x + 2y + xy, independent components have variances 1, 4 and 1.
    x, y = _factorial_design(repeats=4).transpose(2, 0, 1)
    f = x + 2 * y + x * y
    result = cross_indices(np.stack([f, f + 100]), seed=42)
    np.testing.assert_allclose(result.s1, [1 / 6, 4 / 6])
    np.testing.assert_allclose(result.st, [2 / 6, 5 / 6])


def test_parameter_changing_only_the_number_of_draws():
    # Exhaust the two independent signs available to each of two seeds.
    # y controls whether a draw is skipped. In both cases E[output | x,y] = x.
    def simulate(x, y, draws):
        stream = iter(draws)
        if y > 0:
            next(stream)
        return x + next(stream)

    values = np.array([
        [[simulate(x, y, signs[k:k + 2]) for x, y in block]
         for signs in product((-1, 1), repeat=4) for block in _factorial_design()]
        for k in (0, 2)
    ])
    # Changing y does disturb individual realisations.
    assert np.all((values[:, :, 0] != values[:, :, 2]).any(axis=1))
    result = cross_indices(values, seed=42)
    np.testing.assert_array_equal(result.st, [1, 0])
    assert result.st_low[1] < 0 < result.st_high[1]


def test_pool_pair_products_before_dividing_and_keep_signs():
    x, y = _factorial_design(repeats=4).transpose(2, 0, 1)
    # Cross variance components for x and y sum to 1*2 + 1*3 + 2*3 and 3*1.
    result = cross_indices(np.stack([x + y, 2 * x + y, 3 * x + y]), seed=7)
    np.testing.assert_allclose(result.st, [11 / 14, 3 / 14])
    # Anti-aligned x contributions have a negative finite-sample estimate.
    result = cross_indices(np.stack([x + 2 * y, -x + 2 * y, 2 * y]), seed=123)
    np.testing.assert_allclose(result.st, [-1 / 11, 12 / 11])


def test_resample_complete_blocks_with_matching_indices_across_seeds():
    # Both distinct blocks give ST=5/3. Repeating either block gives ST=2.
    # Independent resampling across seeds could also yield ST=3.
    blocks = np.array([[0, 1, 1], [0, 3, 3]])
    result = cross_indices(np.stack([blocks, blocks]), seed=0)
    np.testing.assert_allclose(result.st, [5 / 3])
    np.testing.assert_allclose(result.st_low, [5 / 3])
    np.testing.assert_allclose(result.st_high, [2])
    np.testing.assert_allclose(result.st_conf, [1 / 6])


def test_cross_requires_at_least_two_seeds():
    with pytest.raises(ValueError, match="at least two"):
        cross_indices(np.array([[[0, 1, 1]]]), seed=0)


@pytest.mark.parametrize("bad", [np.inf, np.nan])
def test_reject_invalid_hybrid_even_if_base_rows_vary(bad):
    with pytest.raises(ValueError, match="finite"):
        cross_indices(np.array([[[0, 1, 1]], [[0, bad, 1]]]), seed=7)


@pytest.mark.parametrize("other", [[0, 1, 0], [1, 0, 0]])
def test_reject_nonpositive_cross_covariance(other):
    with pytest.raises(ValueError, match="covariance"):
        cross_indices(np.array([[[0, 1, 1]], [other]]), seed=123)


def test_never_discard_a_degenerate_bootstrap_draw():
    blocks = np.array([[0, 1, 1], [0, 1, 0]])
    with pytest.raises(ValueError, match="bootstrap.*covariance"):
        cross_indices(np.stack([blocks, blocks]), seed=42)

"""Small statistics helpers (no SciPy dependency)."""

from __future__ import annotations

from math import comb, sqrt


def wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def fisher_two_sided(a: int, b: int, c: int, d: int) -> float:
    """Exact test on the 2x2 table [[a, b], [c, d]]."""
    n1, n2, k = a + b, c + d, a + c
    pmf = lambda x: comb(n1, x) * comb(n2, k - x) / comb(n1 + n2, k)
    lo, hi = max(0, k - n2), min(k, n1)
    p0 = pmf(a)
    return min(1.0, sum(pmf(x) for x in range(lo, hi + 1) if pmf(x) <= p0 * (1 + 1e-9)))

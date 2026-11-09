"""Uncertainty statistics in exact arithmetic (no floats, so every artifact stays reproducible and float-free).

* ``wilson(k, n)``: the 95% Wilson score interval for a binomial proportion k / n (z = 1.96), the standard choice for small samples
  and for proportions at 0 or 1 where the normal interval fails. The square root is an integer square root of a rational scaled to
  twelve decimals. Bounds are rounded outwards to four decimals (lower down, upper up), so the printed interval always contains the
  exact one.
* ``sign_test(b, c)``: the exact two-sided binomial sign (McNemar) test on discordant pairs: ``b`` pairs where the first policy
  succeeded and the second failed, ``c`` the reverse. The p-value is returned as a four-decimal string rounded up.

When these are appropriate: Wilson treats the n units as independent Bernoulli trials. Here a unit is one question (or one question
instance) of one world; questions share a world and a corpus, so the intervals understate real uncertainty somewhat, and clean and
missing-evidence instances of the same question are never pooled. They say nothing about cost or latency (means of skewed
quantities) and are not given for them.
"""

from __future__ import annotations

from fractions import Fraction
from math import comb, isqrt
from typing import Optional

__all__ = ["wilson", "sign_test", "decimal"]

_Z_NUM, _Z_DEN = 196, 100  # z = 1.96


def decimal(value: Fraction, places: int = 4, *, up: bool = False) -> str:
    """A non-negative rational as a decimal string, rounded down (or up when ``up``)."""
    scale = 10**places
    scaled = -(-value.numerator * scale // value.denominator) if up else value.numerator * scale // value.denominator
    return f"{scaled // scale}.{scaled % scale:0{places}d}"


def wilson(k: int, n: int) -> Optional[dict]:
    """``{"k", "n", "p", "low", "high"}`` or ``None`` when n = 0."""
    if isinstance(k, bool) or isinstance(n, bool) or not isinstance(k, int) or not isinstance(n, int) or n < 0 or not 0 <= k <= n:
        raise ValueError(f"expected integers with 0 <= k <= n, got k={k!r}, n={n!r}")
    if n == 0:
        return None
    z2 = Fraction(_Z_NUM * _Z_NUM, _Z_DEN * _Z_DEN)
    shrink = 1 + z2 * Fraction(1, n)
    inverse = Fraction(shrink.denominator, shrink.numerator)
    centre = (Fraction(k, n) + z2 * Fraction(1, 2 * n)) * inverse
    radicand = Fraction(k * (n - k), n**3) + z2 * Fraction(1, 4 * n * n)
    root = Fraction(isqrt(radicand.numerator * 10**12 // radicand.denominator), 10**6)
    half = Fraction(_Z_NUM, _Z_DEN) * root * inverse
    return {"k": k, "n": n, "p": decimal(Fraction(k, n)), "low": decimal(max(Fraction(0), centre - half)),
            "high": decimal(min(Fraction(1), centre + half), up=True)}


def sign_test(b: int, c: int) -> dict:
    """The exact two-sided sign test on ``b`` and ``c`` discordant pairs."""
    for value in (b, c):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"discordant counts are non-negative integers, got {value!r}")
    n = b + c
    if n == 0:
        return {"first_only": b, "second_only": c, "p_two_sided": "1.0000"}
    tail = sum(comb(n, i) for i in range(min(b, c) + 1))
    p = min(Fraction(1), Fraction(2 * tail, 2**n))
    return {"first_only": b, "second_only": c, "p_two_sided": decimal(p, up=True)}

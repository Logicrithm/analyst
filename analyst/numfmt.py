"""Numbers written the Indian way, everywhere the analyst writes one: 19,64,536 (not 1,964,536); 2.35 crore.

    indian(1964536)        -> '19,64,536'
    indian(1234.5, 1)      -> '1,234.5'
    short(23456789)        -> '2.35 crore'     (only from one crore up; below that the full number is clearer)
    share(0.265)           -> '27%'            (one rule everywhere: whole numbers from 10%, one decimal below)
    share(0.028)           -> '2.8%'
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal


def indian(v: float, decimals: int = 0) -> str:
    neg = v < 0
    s = f"{abs(v):.{decimals}f}"
    whole, _, frac = s.partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return ("-" if neg else "") + whole + (f".{frac}" if frac else "")


def short(v: float) -> str:
    """A big number in words people use in India: crore from 1,00,00,000 up; the full number below it."""
    a = abs(v)
    if a >= 1e7:
        return ("-" if v < 0 else "") + f"{a / 1e7:,.2f} crore"
    return indian(v)


def share(v: float) -> str:
    """A fraction as a percentage, rounded the same way wherever it appears (so 26.5% is never also '27%')."""
    p = Decimal(repr(float(v) * 100))
    if p == 0 or abs(p) >= Decimal("9.95"):
        return f"{p.quantize(Decimal('1'), ROUND_HALF_UP)}%"
    return f"{p.quantize(Decimal('0.1'), ROUND_HALF_UP).normalize():f}%"

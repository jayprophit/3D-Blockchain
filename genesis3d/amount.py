"""Deterministic money for Genesis.

Handoff section 30: never use binary floating point for cryptocurrency balances.
All values are integer atomic units. The native unit has 18 decimal positions
(the Rust core types these as `u128`).
"""
from __future__ import annotations

from dataclasses import dataclass

DECIMALS = 18
UNIT: int = 10 ** DECIMALS  # 1 GEN in atomic units
U128_MAX: int = 2 ** 128 - 1


class AmountError(ValueError):
    pass


@dataclass(frozen=True, order=True)
class Amount:
    """An exact quantity of atomic units. Immutable and hashable."""

    atomic: int

    def __post_init__(self) -> None:
        if isinstance(self.atomic, bool) or not isinstance(self.atomic, int):
            raise AmountError("Amount requires integer atomic units, not float")
        if self.atomic < 0:
            raise AmountError("Amount cannot be negative")
        if self.atomic > U128_MAX:
            raise AmountError("Amount exceeds u128 range")

    # ---- construction -------------------------------------------------
    @classmethod
    def from_int(cls, whole: int) -> "Amount":
        return cls(whole * UNIT)

    @classmethod
    def parse(cls, text: str) -> "Amount":
        """Parse a decimal string like '12.5' into atomic units without floats."""
        text = text.strip()
        if not text or text.startswith("-") or text.startswith("+"):
            raise AmountError(f"invalid amount: {text!r}")
        if text.count(".") > 1:
            raise AmountError(f"invalid amount: {text!r}")
        whole, _, frac = text.partition(".")
        if not whole.isdigit() or (frac and not frac.isdigit()):
            raise AmountError(f"invalid amount: {text!r}")
        if len(frac) > DECIMALS:
            raise AmountError("too many decimal places (max 18)")
        return cls(int(whole) * UNIT + int(frac.ljust(DECIMALS, "0") or "0"))

    # ---- presentation -------------------------------------------------
    def format(self, decimals: int = DECIMALS) -> str:
        unit = 10 ** decimals
        whole, frac = divmod(self.atomic, unit)
        if frac == 0:
            return str(whole)
        return f"{whole}.{str(frac).rjust(decimals, '0').rstrip('0')}"

    def __str__(self) -> str:
        return self.format()

    # ---- arithmetic ---------------------------------------------------
    def __add__(self, other: "Amount") -> "Amount":
        if not isinstance(other, Amount):
            return NotImplemented
        return Amount(self.atomic + other.atomic)

    def __sub__(self, other: "Amount") -> "Amount":
        if not isinstance(other, Amount):
            return NotImplemented
        return Amount(self.atomic - other.atomic)

    def __mul__(self, k: int) -> "Amount":
        if isinstance(k, bool) or not isinstance(k, int):
            raise AmountError("Amount can only be scaled by an integer")
        return Amount(self.atomic * k)

    __rmul__ = __mul__

    def bps(self, basis_points: int) -> "Amount":
        """Return basis_points/10_000 of this amount, rounding down (floor)."""
        if isinstance(basis_points, bool) or not isinstance(basis_points, int):
            raise AmountError("basis points must be int")
        if not 0 <= basis_points <= 10_000:
            raise AmountError("basis points out of range")
        return Amount(self.atomic * basis_points // 10_000)

    def __bool__(self) -> bool:
        return self.atomic != 0


ZERO = Amount(0)

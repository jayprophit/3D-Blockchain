"""Economy layer for the Genesis 3D Blockchain prototype.

Contains (all in integer atomic units, see amount.py):
  - TokenRegistry   : native GEN + user token factory, balances, allowances
  - ConstantProductPool : x * y = k AMM with fees, slippage limits, LP shares
  - InteractionRewards  : bounded participation emissions with per-actor caps
  - AffiliateProgramme  : compliant revenue sharing tied to genuine sales
  - FiatAdapter / MockBankAdapter : explicit fiat settlement boundary
  - TaxLedger           : FIFO capital-gains lots, off-consensus reporting

Prototype only; none of this is audited or connected to a network.
"""
from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .amount import Amount, ZERO, AmountError
from .crypto import hash_obj

BPS = 10_000


class EconomyError(ValueError):
    pass


# ===========================================================================
# Token factory & balances (handoff sections 20-22)
# ===========================================================================
@dataclass(frozen=True)
class TokenConfig:
    token_id: str
    name: str
    symbol: str
    decimals: int
    owner: str
    initial_supply: int           # atomic units
    max_supply: Optional[int]
    mintable: bool = True
    burnable: bool = True
    transferable: bool = True
    website: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def max_amount(self) -> Optional[Amount]:
        return None if self.max_supply is None else Amount(self.max_supply)


NATIVE_ID = "GEN"


class TokenRegistry:
    """Token factory plus account balances and allowances.

    A real implementation persists this as ledger state with a state root.
    """

    def __init__(self) -> None:
        self.tokens: Dict[str, TokenConfig] = {}
        self.balances: Dict[Tuple[str, str], Amount] = {}
        self.allowances: Dict[Tuple[str, str, str], Amount] = {}
        self._create(TokenConfig(
            token_id=NATIVE_ID, name="Genesis", symbol="GEN", decimals=18, owner="network",
            initial_supply=0, max_supply=None, mintable=True, burnable=True, transferable=True,
            metadata={"native": True},
        ))

    # ---- factory ------------------------------------------------------
    def _create(self, cfg: TokenConfig) -> str:
        if cfg.token_id in self.tokens:
            raise EconomyError("token already exists")
        if not cfg.symbol or len(cfg.symbol) > 12:
            raise EconomyError("invalid symbol")
        if cfg.max_supply is not None and cfg.initial_supply > cfg.max_supply:
            raise EconomyError("initial supply exceeds max supply")
        self.tokens[cfg.token_id] = cfg
        if cfg.initial_supply:
            self.balances[(cfg.token_id, cfg.owner)] = Amount(cfg.initial_supply)
        return cfg.token_id

    def create_token(self, name: str, symbol: str, owner: str, initial_supply: Amount,
                     *, max_supply: Optional[Amount] = None, mintable: bool = True,
                     burnable: bool = True, transferable: bool = True,
                     website: Optional[str] = None, metadata: Optional[Dict[str, Any]] = None,
                     decimals: int = 18) -> str:
        if decimals != 18:
            raise EconomyError("prototype supports 18-decimal tokens only (Amount)")
        token_id = hash_obj({"kind": "token", "name": name, "symbol": symbol, "owner": owner,
                             "website": website or "", "metadata": metadata or {}})
        self._create(TokenConfig(
            token_id=token_id, name=name, symbol=symbol, decimals=18, owner=owner,
            initial_supply=initial_supply.atomic,
            max_supply=None if max_supply is None else max_supply.atomic,
            mintable=mintable, burnable=burnable, transferable=transferable,
            website=website, metadata=metadata or {},
        ))
        return token_id

    def token_by_symbol(self, symbol: str) -> TokenConfig:
        for t in self.tokens.values():
            if t.symbol == symbol:
                return t
        raise EconomyError(f"unknown token symbol {symbol}")

    # ---- helpers ------------------------------------------------------
    def _cfg(self, token_id: str) -> TokenConfig:
        cfg = self.tokens.get(token_id)
        if cfg is None:
            raise EconomyError("unknown token")
        return cfg

    def balance(self, token_id: str, account: str) -> Amount:
        return self.balances.get((token_id, account), ZERO)

    def _credit(self, token_id: str, account: str, amount: Amount) -> None:
        self.balances[(token_id, account)] = self.balance(token_id, account) + amount

    def _debit(self, token_id: str, account: str, amount: Amount) -> None:
        bal = self.balance(token_id, account)
        if amount > bal:
            raise EconomyError("insufficient balance")
        self.balances[(token_id, account)] = bal - amount

    # ---- operations ---------------------------------------------------
    def mint(self, token_id: str, to: str, amount: Amount, by: str) -> None:
        cfg = self._cfg(token_id)
        if not cfg.mintable:
            raise EconomyError("token is not mintable")
        if by != cfg.owner and by != "network":
            raise EconomyError("only the owner or network may mint")
        if cfg.max_supply is not None:
            total = sum((v.atomic for (t, _a), v in self.balances.items() if t == token_id), 0)
            if total + amount.atomic > cfg.max_supply:
                raise EconomyError("max supply exceeded")
        self._credit(token_id, to, amount)

    def burn(self, token_id: str, from_: str, amount: Amount) -> None:
        cfg = self._cfg(token_id)
        if not cfg.burnable:
            raise EconomyError("token is not burnable")
        self._debit(token_id, from_, amount)

    def transfer(self, token_id: str, from_: str, to: str, amount: Amount) -> None:
        cfg = self._cfg(token_id)
        if not cfg.transferable:
            raise EconomyError("token is not transferable")
        if amount.atomic == 0:
            return
        self._debit(token_id, from_, amount)
        self._credit(token_id, to, amount)

    def approve(self, token_id: str, owner: str, spender: str, amount: Amount) -> None:
        self._cfg(token_id)
        self.allowances[(token_id, owner, spender)] = amount

    def allowance(self, token_id: str, owner: str, spender: str) -> Amount:
        return self.allowances.get((token_id, owner, spender), ZERO)

    def transfer_from(self, token_id: str, spender: str, from_: str, to: str, amount: Amount) -> None:
        allowed = self.allowance(token_id, from_, spender)
        if amount > allowed:
            raise EconomyError("allowance exceeded")
        self.transfer(token_id, from_, to, amount)
        self.allowances[(token_id, from_, spender)] = allowed - amount

    def total_supply(self, token_id: str) -> Amount:
        self._cfg(token_id)
        return Amount(sum((v.atomic for (t, _a), v in self.balances.items() if t == token_id), 0))


# ===========================================================================
# Constant-product AMM (handoff sections 23-24)
# ===========================================================================
class ConstantProductPool:
    """x * y = k pool over two token ids, integer math only.

    output = (reserve_out * amount_in_after_fee) /
             (reserve_in * BPS + amount_in_after_fee)
    """

    def __init__(self, registry: TokenRegistry, token_a: str, token_b: str, fee_bps: int = 30) -> None:
        if token_a == token_b:
            raise EconomyError("pool tokens must differ")
        if not 0 <= fee_bps < BPS:
            raise EconomyError("bad fee")
        self.registry = registry
        self.token_a = token_a
        self.token_b = token_b
        self.fee_bps = fee_bps
        self.reserve_a: int = 0
        self.reserve_b: int = 0
        self.total_shares: int = 0
        self.shares: Dict[str, int] = {}
        registry._cfg(token_a)
        registry._cfg(token_b)

    # -- pure maths -----------------------------------------------------
    def get_amount_out(self, token_in: str, amount_in: Amount) -> Amount:
        if amount_in.atomic == 0:
            return ZERO
        if token_in == self.token_a:
            r_in, r_out = self.reserve_a, self.reserve_b
        elif token_in == self.token_b:
            r_in, r_out = self.reserve_b, self.reserve_a
        else:
            raise EconomyError("unknown token for pool")
        if r_in == 0 or r_out == 0:
            raise EconomyError("pool has no liquidity")
        in_after_fee = amount_in.atomic * (BPS - self.fee_bps)
        out = (r_out * in_after_fee) // (r_in * BPS + in_after_fee)
        return Amount(out)

    def price_impact_bps(self, token_in: str, amount_in: Amount) -> int:
        """Slippage vs. the current marginal (no-fee) price, in basis points."""
        if token_in == self.token_a:
            r_in, r_out = self.reserve_a, self.reserve_b
        elif token_in == self.token_b:
            r_in, r_out = self.reserve_b, self.reserve_a
        else:
            raise EconomyError("unknown token for pool")
        if r_in == 0 or r_out == 0:
            raise EconomyError("pool has no liquidity")
        out = self.get_amount_out(token_in, amount_in).atomic
        if out == 0:
            return BPS
        ideal_out = amount_in.atomic * r_out / r_in
        return max(0, int((1 - out / ideal_out) * BPS))

    # -- liquidity ------------------------------------------------------
    def add_liquidity(self, provider: str, max_a: Amount, max_b: Amount) -> int:
        """Deposit up to max_a/max_b at the current ratio; returns LP shares minted."""
        if self.total_shares == 0:
            a, b = max_a.atomic, max_b.atomic
            if a == 0 or b == 0:
                raise EconomyError("initial liquidity must be non-zero")
            shares = math.isqrt(a * b)
            if shares == 0:
                raise EconomyError("initial liquidity too small")
            self.registry.transfer(self.token_a, provider, "pool", max_a)
            self.registry.transfer(self.token_b, provider, "pool", max_b)
            self.reserve_a, self.reserve_b = a, b
        else:
            # amount a needed for max_b at current ratio, and vice versa
            a_from_b = (max_b.atomic * self.reserve_a) // self.reserve_b
            if a_from_b <= max_a.atomic:
                a, b = a_from_b, max_b.atomic
            else:
                b = (max_a.atomic * self.reserve_b) // self.reserve_a
                a = max_a.atomic
            if a == 0 or b == 0:
                raise EconomyError("deposit too small")
            s_a = a * self.total_shares // self.reserve_a
            s_b = b * self.total_shares // self.reserve_b
            shares = min(s_a, s_b)
            # re-derive exact amounts for the chosen share count to avoid dust drift
            a = (shares * self.reserve_a + self.total_shares - 1) // self.total_shares
            b = (shares * self.reserve_b + self.total_shares - 1) // self.total_shares
            if a > max_a.atomic or b > max_b.atomic:
                raise EconomyError("liquidity amounts exceed limits")
            self.registry.transfer(self.token_a, provider, "pool", Amount(a))
            self.registry.transfer(self.token_b, provider, "pool", Amount(b))
            self.reserve_a += a
            self.reserve_b += b
        self.total_shares += shares
        self.shares[provider] = self.shares.get(provider, 0) + shares
        return shares

    def remove_liquidity(self, provider: str, shares: int) -> Tuple[Amount, Amount]:
        owned = self.shares.get(provider, 0)
        if shares <= 0 or shares > owned:
            raise EconomyError("insufficient LP shares")
        a_out = self.reserve_a * shares // self.total_shares
        b_out = self.reserve_b * shares // self.total_shares
        self.reserve_a -= a_out
        self.reserve_b -= b_out
        self.total_shares -= shares
        self.shares[provider] = owned - shares
        self.registry.transfer(self.token_a, "pool", provider, Amount(a_out))
        self.registry.transfer(self.token_b, "pool", provider, Amount(b_out))
        return Amount(a_out), Amount(b_out)

    # -- swaps ----------------------------------------------------------
    def swap(self, trader: str, token_in: str, amount_in: Amount, min_out: Amount = ZERO) -> Amount:
        if min_out.atomic and amount_in.atomic == 0:
            raise EconomyError("nothing to swap")
        out = self.get_amount_out(token_in, amount_in)
        if out < min_out:
            raise EconomyError("slippage tolerance exceeded")
        if token_in == self.token_a:
            token_out = self.token_b
        elif token_in == self.token_b:
            token_out = self.token_a
        else:
            raise EconomyError("unknown token for pool")
        self.registry.transfer(token_in, trader, "pool", amount_in)
        self.registry.transfer(token_out, "pool", trader, out)
        if token_in == self.token_a:
            self.reserve_a += amount_in.atomic
            self.reserve_b -= out.atomic
        else:
            self.reserve_b += amount_in.atomic
            self.reserve_a -= out.atomic
        return out

    @property
    def invariant(self) -> int:
        return self.reserve_a * self.reserve_b


# ===========================================================================
# Interaction rewards (handoff sections 15-16, 36)
# ===========================================================================
class InteractionRewards:
    """Participation emissions, bounded and anti-fraud aware.

    - emission_cap: maximum total emission per epoch (in atomic units)
    - actor_cap   : maximum any single actor may earn per epoch
    - each action earns a fraction of the cap, scaled by a trust score (0..10000)
    - validation of actions is assumed to happen before `record` is called
    """

    WEIGHTS_BPS = {
        "comment": 1, "like": 1, "share": 2, "upload": 5, "video": 10,
        "website": 10, "data": 3, "purchase": 5, "validation": 15,
        "development": 25, "storage": 8, "liquidity": 10,
    }

    def __init__(self, emission_cap: Amount, actor_cap: Optional[Amount] = None, epoch: int = 0) -> None:
        self.emission_cap = emission_cap
        self.actor_cap = actor_cap if actor_cap is not None else emission_cap.bps(500)  # 5%
        self.epoch = epoch
        self.distributed: Dict[int, int] = {}
        self.by_actor: Dict[Tuple[int, str], int] = {}
        self.ledger: List[Tuple[int, str, str, Amount]] = []

    def _distributed(self) -> int:
        return self.distributed.get(self.epoch, 0)

    def available(self) -> Amount:
        return Amount(max(0, self.emission_cap.atomic - self._distributed()))

    def record(self, actor: str, kind: str, trust_bps: int = 10_000, *, count: int = 1) -> Amount:
        if kind not in self.WEIGHTS_BPS:
            raise EconomyError(f"unknown interaction kind: {kind}")
        if not 0 <= trust_bps <= BPS:
            raise EconomyError("trust_bps out of range")
        if count < 1:
            raise EconomyError("count must be >= 1")
        raw = self.emission_cap.bps(self.WEIGHTS_BPS[kind]) * count
        weighted = Amount(raw.atomic * trust_bps // BPS)
        already = self.by_actor.get((self.epoch, actor), 0)
        room_actor = max(0, self.actor_cap.atomic - already)
        room_epoch = max(0, self.emission_cap.atomic - self._distributed())
        reward = Amount(min(weighted.atomic, room_actor, room_epoch))
        if reward.atomic:
            self.distributed[self.epoch] = self._distributed() + reward.atomic
            self.by_actor[(self.epoch, actor)] = already + reward.atomic
            self.ledger.append((self.epoch, actor, kind, reward))
        return reward

    def next_epoch(self) -> None:
        self.epoch += 1


# ===========================================================================
# Affiliate / revenue sharing (handoff sections 34-35)
# ===========================================================================
class AffiliateProgramme:
    """Revenue share on genuine economic activity only.

    Handoff example split of a sale: merchant 94%, network 1%, affiliate 3%,
    customer reward 2%. No reward exists for recruiting alone.
    """

    DEFAULT_SPLIT = {"merchant": 9400, "network": 100, "affiliate": 300, "customer": 200}

    def __init__(self, split_bps: Optional[Dict[str, int]] = None) -> None:
        split = dict(split_bps or self.DEFAULT_SPLIT)
        if set(split) != {"merchant", "network", "affiliate", "customer"}:
            raise EconomyError("split must name merchant, network, affiliate and customer")
        if sum(split.values()) != BPS or any(v < 0 for v in split.values()):
            raise EconomyError("split must sum to 10000 basis points")
        self.split = split

    def distribute(self, sale: Amount, affiliate: Optional[str] = None,
                   customer: Optional[str] = None, merchant: str = "merchant") -> Dict[str, Amount]:
        out: Dict[str, Amount] = {}
        ratio = sale.bps(self.split["merchant"])
        out[merchant] = ratio
        out["network"] = sale.bps(self.split["network"])
        aff = sale.bps(self.split["affiliate"]) if affiliate else ZERO
        cust = sale.bps(self.split["customer"]) if customer else ZERO
        out[affiliate or "affiliate(unclaimed)"] = aff
        out[customer or "customer(unclaimed)"] = cust
        dust = sale - sum(out.values(), ZERO)
        out[merchant] = out[merchant] + dust      # dust accrues to merchant so the sale balances exactly
        return out


# ===========================================================================
# Fiat adapters (handoff section 32)
# ===========================================================================
@dataclass(frozen=True)
class FiatSettlement:
    settlement_id: str
    provider: str
    account: str
    currency: str
    amount_minor: int          # integer minor units (e.g. pence)
    reference: str
    direction: str             # "deposit" | "withdrawal"
    timestamp: int


class FiatAdapter(ABC):
    """A fiat adapter never invents a balance: it records externally settled flows."""
    currency: str
    provider: str

    @abstractmethod
    def deposit(self, account: str, amount_minor: int, reference: str, timestamp: int = 0) -> FiatSettlement: ...

    @abstractmethod
    def withdraw(self, account: str, amount_minor: int, reference: str, timestamp: int = 0) -> FiatSettlement: ...

    @abstractmethod
    def balance_minor(self, account: str) -> int: ...


class MockBankAdapter(FiatAdapter):
    """In-memory test adapter. Never use for real money."""

    def __init__(self, provider: str = "mock-bank", currency: str = "GBP") -> None:
        self.provider = provider
        self.currency = currency
        self._balances: Dict[str, int] = {}
        self.settlements: List[FiatSettlement] = []

    def _record(self, account: str, amount_minor: int, reference: str, direction: str, timestamp: int) -> FiatSettlement:
        if amount_minor <= 0:
            raise EconomyError("amount must be positive")
        if direction == "withdrawal" and self._balances.get(account, 0) < amount_minor:
            raise EconomyError("insufficient fiat balance")
        delta = amount_minor if direction == "deposit" else -amount_minor
        self._balances[account] = self._balances.get(account, 0) + delta
        sid = hash_obj({"provider": self.provider, "account": account, "amount": amount_minor,
                        "reference": reference, "direction": direction, "timestamp": timestamp})
        s = FiatSettlement(sid, self.provider, account, self.currency, amount_minor, reference, direction, timestamp)
        self.settlements.append(s)
        return s

    def deposit(self, account: str, amount_minor: int, reference: str, timestamp: int = 0) -> FiatSettlement:
        return self._record(account, amount_minor, reference, "deposit", timestamp)

    def withdraw(self, account: str, amount_minor: int, reference: str, timestamp: int = 0) -> FiatSettlement:
        return self._record(account, amount_minor, reference, "withdrawal", timestamp)

    def balance_minor(self, account: str) -> int:
        return self._balances.get(account, 0)


# ===========================================================================
# Capital gains lots (handoff section 33) — off-consensus accounting
# ===========================================================================
@dataclass
class Lot:
    asset: str
    quantity: int              # atomic units
    cost_minor: int            # total acquisition cost in minor currency units
    acquired_at: int


@dataclass(frozen=True)
class Disposal:
    asset: str
    quantity: int
    proceeds_minor: int
    cost_basis_minor: int
    gain_minor: int
    tax_year: str
    disposed_at: int


class TaxLedger:
    """FIFO lot accounting in integer minor currency units. Reporting only."""

    def __init__(self) -> None:
        self.lots: Dict[str, List[Lot]] = {}
        self.disposals: List[Disposal] = []

    def acquire(self, asset: str, quantity: Amount, cost_minor: int, acquired_at: int = 0) -> Lot:
        if cost_minor < 0:
            raise EconomyError("cost cannot be negative")
        lot = Lot(asset, quantity.atomic, cost_minor, acquired_at)
        self.lots.setdefault(asset, []).append(lot)
        return lot

    @staticmethod
    def _year(ts: int) -> str:
        # naive UTC year from unix seconds; production uses a jurisdiction calendar module
        import datetime
        return str(datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).year)

    def dispose(self, asset: str, quantity: Amount, proceeds_minor: int, disposed_at: int = 0) -> List[Disposal]:
        """Sell quantity using FIFO lots; returns one Disposal per consumed lot."""
        if proceeds_minor < 0:
            raise EconomyError("proceeds cannot be negative")
        lots = [l for l in self.lots.get(asset, []) if l.quantity > 0]
        remaining = quantity.atomic
        available = sum(l.quantity for l in lots)
        if remaining > available:
            raise EconomyError("cannot dispose more than held")
        out: List[Disposal] = []
        # proceeds allocated pro-rata to the whole disposal
        for lot in lots:
            if remaining == 0:
                break
            take = min(lot.quantity, remaining)
            cost_part = lot.cost_minor if take == lot.quantity else lot.cost_minor * take // lot.quantity
            proceeds_part = proceeds_minor if take == quantity.atomic else proceeds_minor * take // quantity.atomic
            lot.cost_minor -= cost_part
            lot.quantity -= take
            remaining -= take
            d = Disposal(asset, take, proceeds_part, cost_part, proceeds_part - cost_part,
                         self._year(disposed_at), disposed_at)
            self.disposals.append(d)
            out.append(d)
        return out

    def realised_gain_minor(self, tax_year: Optional[str] = None) -> int:
        return sum(d.gain_minor for d in self.disposals if tax_year is None or d.tax_year == tax_year)

"""Pluggable consensus engines (handoff sections 7, 19).

One interface, many engines:

    initialize() / validate_transaction() / select_proposer() / validate_block()
    finalize_block() / calculate_reward() / handle_penalty()

Governance selects the active engine; engines are not stacked or run
simultaneously. Each engine here is a single-process prototype used to pin
down semantics, not a networked implementation.
"""
from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple

from .amount import Amount, ZERO

Hash32 = bytes


class ConsensusError(ValueError):
    pass


def _rank(seed: bytes, key: str) -> int:
    return int.from_bytes(hashlib.sha256(seed + key.encode()).digest(), "big")


def _weighted_pick(seed: bytes, candidates: List[Tuple[str, Amount]]) -> Optional[str]:
    """Deterministic stake/score-weighted choice. No floats, no PRNG state."""
    positive = [(k, w) for k, w in candidates if w.atomic > 0]
    if not positive:
        return None
    total = sum(w.atomic for _, w in positive)
    target = int.from_bytes(hashlib.sha256(seed).digest(), "big") % total
    acc = 0
    for key, w in sorted(positive):
        acc += w.atomic
        if target < acc:
            return key
    return sorted(positive)[-1][0]


class ConsensusEngine(ABC):
    name: str = "base"

    @abstractmethod
    def initialize(self, **params: Any) -> None: ...

    def validate_transaction(self, tx: Dict[str, Any]) -> bool:
        """Basic stateless checks; engines may add more."""
        return bool(tx.get("from")) and bool(tx.get("nonce") is not None)

    @abstractmethod
    def select_proposer(self, seed: bytes) -> Optional[str]: ...

    @abstractmethod
    def validate_block(self, block: Dict[str, Any]) -> bool: ...

    def finalize_block(self, block: Dict[str, Any]) -> Dict[str, Any]:
        block["finalized"] = True
        return block

    @abstractmethod
    def calculate_reward(self, validator: str) -> Amount: ...

    def handle_penalty(self, validator: str, fraction_bps: int) -> Amount:
        """Default penalty: no-op returning zero."""
        return ZERO

    @property
    @abstractmethod
    def minimal_stake(self) -> Amount: ...


# ---------------------------------------------------------------------------
# Proof of Stake
# ---------------------------------------------------------------------------
class ProofOfStake(ConsensusEngine):
    name = "PoS"

    def __init__(self, reward_pool: Amount, min_stake: Amount, slashing_bps: int = 5000) -> None:
        self.stakes: Dict[str, Amount] = {}
        self.reward_pool = reward_pool
        self._min_stake = min_stake
        self.slashing_bps = slashing_bps
        self.initialized = False

    """PoS: validators lock stake; proposer selected proportional to stake; rewards pro-rata;
    equivocation/penalty slashes a fraction of the validator's stake."""

    def initialize(self, **params: Any) -> None:
        stakes = params.get("stakes", {})
        self.stakes = {k: v if isinstance(v, Amount) else Amount.parse(str(v)) for k, v in stakes.items()}
        self.initialized = True

    def stake(self, validator: str, amount: Amount) -> None:
        self.stakes[validator] = self.stakes.get(validator, ZERO) + amount

    def unstake(self, validator: str, amount: Amount) -> Amount:
        bal = self.stakes.get(validator, ZERO)
        if amount > bal:
            raise ConsensusError("insufficient stake")
        self.stakes[validator] = bal - amount
        return amount

    @property
    def minimal_stake(self) -> Amount:
        return self._min_stake

    def eligible(self) -> List[Tuple[str, Amount]]:
        return [(k, v) for k, v in self.stakes.items() if v >= self._min_stake]

    def select_proposer(self, seed: bytes) -> Optional[str]:
        return _weighted_pick(seed, self.eligible())

    def validate_block(self, block: Dict[str, Any]) -> bool:
        return self.initialized and block.get("proposer") in dict(self.eligible())

    def calculate_reward(self, validator: str) -> Amount:
        eligible = self.eligible()
        total = sum((v.atomic for _, v in eligible), 0)
        if total == 0 or validator not in dict(eligible):
            return ZERO
        return Amount(self.reward_pool.atomic * dict(eligible)[validator].atomic // total)

    def handle_penalty(self, validator: str, fraction_bps: int = 0) -> Amount:
        bps = fraction_bps or self.slashing_bps
        bal = self.stakes.get(validator, ZERO)
        slash = bal.bps(bps)
        self.stakes[validator] = bal - slash
        return slash


# ---------------------------------------------------------------------------
# Delegated Proof of Stake
# ---------------------------------------------------------------------------
class DelegatedProofOfStake(ProofOfStake):
    name = "DPoS"

    def __init__(self, reward_pool: Amount, min_stake: Amount, delegate_count: int = 21) -> None:
        super().__init__(reward_pool, min_stake)
        self.delegate_count = delegate_count
        self.delegations: Dict[str, Dict[str, Amount]] = {}  # voter -> {delegate: amount}

    def initialize(self, **params: Any) -> None:
        super().initialize(**params)
        self.delegations = {}

    def delegate(self, voter: str, delegate: str, amount: Amount) -> None:
        if amount > self.stakes.get(voter, ZERO):
            raise ConsensusError("cannot delegate more than stake")
        bucket = self.delegations.setdefault(voter, {})
        bucket[delegate] = bucket.get(delegate, ZERO) + amount

    def vote_weight(self) -> Dict[str, Amount]:
        """Own stake + delegated stake per delegate."""
        weights: Dict[str, Amount] = {k: v for k, v in self.stakes.items()}
        for voter, bucket in self.delegations.items():
            for delegate, amount in bucket.items():
                weights[delegate] = weights.get(delegate, ZERO) + amount
        return weights

    def top_delegates(self) -> List[Tuple[str, Amount]]:
        ranked = sorted(self.vote_weight().items(), key=lambda kv: (-kv[1].atomic, kv[0]))
        return [(k, v) for k, v in ranked[: self.delegate_count] if v >= self._min_stake]

    def select_proposer(self, seed: bytes) -> Optional[str]:
        return _weighted_pick(seed, self.top_delegates())

    def validate_block(self, block: Dict[str, Any]) -> bool:
        return self.initialized and block.get("proposer") in dict(self.top_delegates())

    def calculate_reward(self, validator: str) -> Amount:
        top = self.top_delegates()
        total = sum((v.atomic for _, v in top), 0)
        if total == 0 or validator not in dict(top):
            return ZERO
        return Amount(self.reward_pool.atomic * dict(top)[validator].atomic // total)

    def delegator_share(self, delegate: str, voter: str, validator_commission_bps: int = 1000) -> Amount:
        """Portion of a delegate's reward attributable to one voter, net of commission."""
        reward = self.calculate_reward(delegate)
        weight = self.vote_weight().get(delegate, ZERO)
        delegated = self.delegations.get(voter, {}).get(delegate, ZERO)
        if weight.atomic == 0 or delegated.atomic == 0:
            return ZERO
        gross = Amount(reward.atomic * delegated.atomic // weight.atomic)
        return gross - gross.bps(validator_commission_bps)


# ---------------------------------------------------------------------------
# Proof of Authority
# ---------------------------------------------------------------------------
class ProofOfAuthority(ConsensusEngine):
    name = "PoA"

    def __init__(self, authorities: List[str], reward_pool: Amount = ZERO) -> None:
        self.authorities = list(authorities)
        self.reward_pool = reward_pool
        self.round = 0
        self.initialized = False

    def initialize(self, **params: Any) -> None:
        if "authorities" in params:
            self.authorities = list(params["authorities"])
        self.initialized = True

    def select_proposer(self, seed: bytes) -> Optional[str]:
        if not self.authorities:
            return None
        order = sorted(self.authorities, key=lambda a: _rank(seed, a))
        return order[self.round % len(order)]

    def validate_block(self, block: Dict[str, Any]) -> bool:
        return self.initialized and block.get("proposer") in self.authorities

    def calculate_reward(self, validator: str) -> Amount:
        if validator not in self.authorities or not self.authorities:
            return ZERO
        return Amount(self.reward_pool.atomic // len(self.authorities))

    @property
    def minimal_stake(self) -> Amount:
        return ZERO


# ---------------------------------------------------------------------------
# Proof of Contribution (interaction rewards; anti-fraud caps)
# ---------------------------------------------------------------------------
class ProofOfContribution(ConsensusEngine):
    """Validated contribution, not raw clicks (handoff sections 7, 12).

    Each actor's score per epoch is capped (`max_epoch_score_bps` of a base unit),
    so fake engagement or Sybil accounts cannot mint unbounded currency.
    """
    name = "PoC"
    CONTRIBUTIONS = {"comment": 10, "like": 2, "share": 5, "upload": 40, "video": 60,
                     "validation": 100, "development": 150, "storage": 30}

    def __init__(self, reward_pool: Amount, min_stake: Amount = ZERO, epoch_cap: int = 1_000) -> None:
        self.reward_pool = reward_pool
        self._min_stake = min_stake
        self.epoch_cap = epoch_cap
        self.scores: Dict[str, int] = {}

    def initialize(self, **params: Any) -> None:
        self.scores = {}

    def record(self, actor: str, kind: str, trust_bps: int = 10_000) -> int:
        """Add a validated contribution score to an actor, honouring the epoch cap."""
        base = self.CONTRIBUTIONS.get(kind)
        if base is None:
            raise ConsensusError(f"unknown contribution kind: {kind}")
        if not 0 <= trust_bps <= 10_000:
            raise ConsensusError("trust_bps out of range")
        delta = base * trust_bps // 10_000
        cur = self.scores.get(actor, 0)
        new = min(self.epoch_cap, cur + delta)
        self.scores[actor] = new
        return new - cur

    def select_proposer(self, seed: bytes) -> Optional[str]:
        candidates = [(a, Amount(s)) for a, s in self.scores.items() if Amount(s) >= self._min_stake]
        return _weighted_pick(seed, candidates)

    def validate_block(self, block: Dict[str, Any]) -> bool:
        return block.get("proposer") in self.scores

    def calculate_reward(self, validator: str) -> Amount:
        total = sum(self.scores.values())
        if total == 0 or validator not in self.scores:
            return ZERO
        return Amount(self.reward_pool.atomic * self.scores[validator] // total)

    @property
    def minimal_stake(self) -> Amount:
        return self._min_stake


# ---------------------------------------------------------------------------
# Proof of History (temporal integrity: verifiable tick chain)
# ---------------------------------------------------------------------------
class ProofOfHistory(ConsensusEngine):
    name = "PoH"

    def __init__(self, reward_pool: Amount = ZERO) -> None:
        self.reward_pool = reward_pool
        self.tick: bytes = hashlib.sha256(b"genesis-3d-poh").digest()
        self.tick_count = 0
        self.ticks: List[Tuple[int, bytes, str]] = []   # (index, hash, event)

    def initialize(self, **params: Any) -> None:
        self.tick = params.get("seed", hashlib.sha256(b"genesis-3d-poh").digest())
        self.tick_count = 0
        self.ticks = []

    def advance(self, event: str = "", n: int = 1) -> bytes:
        for _ in range(n):
            self.tick = hashlib.sha256(self.tick).digest()
            self.tick_count += 1
            self.ticks.append((self.tick_count, self.tick, event))
        return self.tick

    @staticmethod
    def verify_ticks(seed: bytes, ticks: List[Tuple[int, bytes, str]]) -> bool:
        cur = seed
        for i, (index, h, _event) in enumerate(ticks, start=1):
            cur = hashlib.sha256(cur).digest()
            if index != i or h != cur:
                return False
        return True

    def select_proposer(self, seed: bytes) -> Optional[str]:
        return hashlib.sha256(self.tick + seed).hexdigest()   # PoH timestamps; leader schedule comes from governance

    def validate_block(self, block: Dict[str, Any]) -> bool:
        return block.get("poh_tick") == self.tick.hex()

    def calculate_reward(self, validator: str) -> Amount:
        return self.reward_pool

    @property
    def minimal_stake(self) -> Amount:
        return ZERO


# ---------------------------------------------------------------------------
# Proof of Work (optional, lightweight)
# ---------------------------------------------------------------------------
class ProofOfWorkLite(ConsensusEngine):
    name = "PoW-lite"

    def __init__(self, difficulty_bits: int = 16, reward_pool: Amount = ZERO, max_nonce: int = 1 << 32) -> None:
        self.difficulty_bits = difficulty_bits
        self.reward_pool = reward_pool
        self.max_nonce = max_nonce

    def initialize(self, **params: Any) -> None:
        self.difficulty_bits = int(params.get("difficulty_bits", self.difficulty_bits))

    def _meets(self, header: bytes, nonce: int) -> bool:
        h = hashlib.sha256(header + nonce.to_bytes(8, "big")).digest()
        val = int.from_bytes(h, "big")
        return val >> (256 - self.difficulty_bits) == 0

    def mine(self, header: bytes) -> Optional[int]:
        for nonce in range(self.max_nonce):
            if self._meets(header, nonce):
                return nonce
        return None

    def verify_nonce(self, header: bytes, nonce: int) -> bool:
        return 0 <= nonce < self.max_nonce and self._meets(header, nonce)

    def select_proposer(self, seed: bytes) -> Optional[str]:
        return hashlib.sha256(seed).hexdigest()

    def validate_block(self, block: Dict[str, Any]) -> bool:
        try:
            header = bytes.fromhex(block["header"])
            return self.verify_nonce(header, int(block["nonce"]))
        except (KeyError, ValueError):
            return False

    def calculate_reward(self, validator: str) -> Amount:
        return self.reward_pool

    @property
    def minimal_stake(self) -> Amount:
        return ZERO


ENGINES = {e.name: e for e in (ProofOfStake, DelegatedProofOfStake, ProofOfAuthority,
                               ProofOfContribution, ProofOfHistory, ProofOfWorkLite)}

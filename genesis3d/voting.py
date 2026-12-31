"""WP-2b: bounded validator voting and quorum certificates (controlled test prototype).

This is the authenticated-agreement layer *above* deterministic head selection:

* a `ValidatorSet` defines membership (hex Ed25519 keys) and integer voting power;
* a `Vote` is a signed statement for (block_id, height, view);
* a `VoteCertificate` is a quorum of valid votes for one block in one view;
* `verify_certificate` re-checks every signature, membership, uniqueness and weight.

Safety assumption (stated, not proven): validators do not equivocate; equivocation
is detectable (`finality.equivocation_evidence`) and the policy hook for slashing
is `ConsensusEngine.handle_penalty`. Liveness assumption: > quorum weight of
validators is online and messages eventually arrive. Partitions below quorum
produce **no** certificate (safety over liveness). Not production consensus.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .crypto import hash_obj, public_key, sign, verify

DOMAIN_VOTE = "genesis3d.vote.v1"


class VotingError(ValueError):
    pass


@dataclass(frozen=True)
class ValidatorSet:
    members: Dict[str, int]          # hex pubkey -> voting power (>= 1)
    quorum_bps: int = 6667           # > 2/3 of total power by default

    def __post_init__(self) -> None:
        if not self.members or any((not isinstance(p, int)) or p <= 0 for p in self.members.values()):
            raise VotingError("validator set needs members with positive power")
        if any(len(k) != 64 for k in self.members):
            raise VotingError("validator keys must be 32-byte hex")
        if not 0 < self.quorum_bps <= 10_000:
            raise VotingError("quorum_bps out of range")

    @property
    def total_power(self) -> int:
        return sum(self.members.values())

    @property
    def quorum_power(self) -> int:
        # smallest integer power that reaches quorum_bps of total
        return (self.total_power * self.quorum_bps + 9_999) // 10_000

    def is_member(self, key: str) -> bool:
        return key in self.members

    def power_of(self, key: str) -> int:
        return self.members.get(key, 0)

    def to_dict(self) -> Dict[str, object]:
        return {"members": dict(sorted(self.members.items())), "quorum_bps": self.quorum_bps}

    @classmethod
    def from_dict(cls, d: Dict[str, object]) -> "ValidatorSet":
        return cls(members={str(k): int(v) for k, v in dict(d["members"]).items()},  # type: ignore[arg-type]
                   quorum_bps=int(d.get("quorum_bps", 6667)))


@dataclass(frozen=True)
class Vote:
    validator: str
    block_id: str
    height: int
    view: int = 0
    timestamp: int = 0
    signature: str = ""

    def header(self) -> Dict[str, object]:
        return {"domain": DOMAIN_VOTE, "kind": "vote", "validator": self.validator, "block_id": self.block_id,
                "height": self.height, "view": self.view, "timestamp": self.timestamp}

    @property
    def id(self) -> str:
        return hash_obj(self.header())

    def verify(self) -> bool:
        try:
            if len(self.block_id) != 64 or self.height < 0 or self.view < 0:
                return False
            return verify(bytes.fromhex(self.validator), bytes.fromhex(self.id), bytes.fromhex(self.signature))
        except (ValueError, TypeError):
            return False


def sign_vote(secret: bytes, block_id: str, height: int, view: int = 0, timestamp: int = 0) -> Vote:
    if len(block_id) != 64:
        raise VotingError("block_id must be a 32-byte hex id")
    base = Vote(validator=public_key(secret).hex(), block_id=block_id, height=height, view=view, timestamp=timestamp)
    return Vote(**{**base.__dict__, "signature": sign(secret, bytes.fromhex(base.id)).hex()})


def tally(vset: ValidatorSet, votes: Iterable[Vote], block_id: str, view: Optional[int] = None) -> Tuple[int, List[Vote]]:
    """Sum voting power of valid, unique, member votes for (block_id, view)."""
    seen: set = set()
    weight = 0
    valid: List[Vote] = []
    for v in votes:
        if not v.verify() or v.block_id != block_id:
            continue
        if view is not None and v.view != view:
            continue
        if not vset.is_member(v.validator) or v.validator in seen:
            continue
        seen.add(v.validator)
        weight += vset.power_of(v.validator)
        valid.append(v)
    return weight, valid


@dataclass(frozen=True)
class VoteCertificate:
    block_id: str
    height: int
    view: int
    votes: Tuple[Vote, ...]
    weight: int

    def verify(self, vset: ValidatorSet) -> bool:
        if not self.votes:
            return False
        if any((not v.verify()) or v.block_id != self.block_id or v.view != self.view or v.height != self.height
               for v in self.votes):
            return False
        keys = [v.validator for v in self.votes]
        if len(keys) != len(set(keys)) or any(not vset.is_member(k) for k in keys):
            return False
        w = sum(vset.power_of(k) for k in keys)
        return w == self.weight and w >= vset.quorum_power


def collect_certificate(vset: ValidatorSet, votes: Iterable[Vote], block_id: str, height: int,
                        view: int = 0) -> Optional[VoteCertificate]:
    """Build a certificate if quorum is reached, else None (no partial certificate is issued)."""
    weight, valid = tally(vset, votes, block_id, view)
    if weight < vset.quorum_power:
        return None
    if any(v.height != height for v in valid):
        return None
    return VoteCertificate(block_id=block_id, height=height, view=view,
                           votes=tuple(sorted(valid, key=lambda v: v.validator)), weight=weight)

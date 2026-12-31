"""Interaction rollup: batch high-frequency signed actions off-chain and anchor them.

QUALIFICATION STATUS: this is **signed-receipt batching + ledger anchoring** — NOT a
fully qualified optimistic or validity rollup. There is no fraud-proof game, no
bonded challenge window, no data-availability committee and no fork-choice
integration. It gives:

  * canonical receipt serialisation with **domain separation** (``DOMAIN``),
  * Ed25519 signature verification and actor binding,
  * per-actor strict nonce ordering and replay rejection,
  * a **Merkle tree** per batch with inclusion proofs (not just a flat root),
  * duplicate-anchoring prevention (a receipt can be anchored at most once),
  * atomic reward accounting: rewards are computed only after the batch node is
    accepted by the ledger, and the trust score is supplied by the rollup operator
    (a validator verdict), **never** self-declared by the actor,
  * bounded resource use (pending queue cap, batch size cap, field length caps),
  * full state export/import for restart recovery (see ``to_dict`` / ``from_dict``).

Rewards minted here are **test assets** (GEN in a prototype with no monetary
value). No live financial issuance or transfer is authorised.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .crypto import hash_obj, public_key, sha256, sign, verify
from .economy import InteractionRewards
from .graph import BlockNode, Coordinate, Ledger

VALID_KINDS = tuple(InteractionRewards.WEIGHTS_BPS.keys())
DOMAIN = "genesis3d.receipt.v1"
MAX_TARGET_LEN = 256
MAX_PENDING = 10_000
MAX_BATCH = 1_000


class ChannelError(ValueError):
    pass


@dataclass(frozen=True)
class Receipt:
    """A signed statement: "at time T, with nonce N, <actor> did <action> on <target>"."""
    id: str
    actor: str            # hex Ed25519 public key
    action: str           # one of economy.InteractionRewards.WEIGHTS_BPS keys
    target: str           # subject: content cid, site id, post id, match id …
    nonce: int
    timestamp: int
    signature: str = ""

    def header(self) -> Dict[str, Any]:
        return {"domain": DOMAIN, "kind": "receipt", "actor": self.actor, "action": self.action,
                "target": self.target, "nonce": self.nonce, "timestamp": self.timestamp}

    def verify(self) -> bool:
        if not self.signature or hash_obj(self.header()) != self.id:
            return False
        try:
            return verify(bytes.fromhex(self.actor), bytes.fromhex(self.id), bytes.fromhex(self.signature))
        except ValueError:
            return False

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "actor": self.actor, "action": self.action, "target": self.target,
                "nonce": self.nonce, "timestamp": self.timestamp, "signature": self.signature}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Receipt":
        return cls(id=str(d["id"]), actor=str(d["actor"]), action=str(d["action"]),
                   target=str(d["target"]), nonce=int(d["nonce"]), timestamp=int(d["timestamp"]),
                   signature=str(d["signature"]))


def sign_receipt(secret: bytes, action: str, target: str, nonce: int, timestamp: int = 0) -> Receipt:
    """Create a signed receipt. `nonce` must strictly increase per actor."""
    if action not in VALID_KINDS:
        raise ChannelError(f"unknown action kind: {action}")
    if not isinstance(nonce, int) or isinstance(nonce, bool) or nonce < 0:
        raise ChannelError("nonce must be a non-negative integer")
    if not isinstance(target, str) or not target or len(target) > MAX_TARGET_LEN:
        raise ChannelError("invalid target")
    actor = public_key(secret).hex()
    header = {"domain": DOMAIN, "kind": "receipt", "actor": actor, "action": action,
              "target": target, "nonce": nonce, "timestamp": timestamp}
    rid = hash_obj(header)
    return Receipt(id=rid, actor=actor, action=action, target=target, nonce=nonce,
                   timestamp=timestamp, signature=sign(secret, bytes.fromhex(rid)).hex())


DOMAIN_VERDICT = "genesis3d.trust-verdict.v1"


@dataclass(frozen=True)
class TrustVerdict:
    """A validator's signed assessment of one receipt (replaces operator-supplied trust).

    The verdict binds: validator key, receipt id, trust score (bps), policy id and time.
    """
    validator: str
    receipt_id: str
    trust_bps: int
    policy_id: str = "default"
    timestamp: int = 0
    signature: str = ""

    def header(self) -> Dict[str, Any]:
        return {"domain": DOMAIN_VERDICT, "kind": "trust-verdict", "validator": self.validator,
                "receipt_id": self.receipt_id, "trust_bps": self.trust_bps,
                "policy_id": self.policy_id, "timestamp": self.timestamp}

    @property
    def id(self) -> str:
        return hash_obj(self.header())

    def verify(self) -> bool:
        try:
            if len(self.receipt_id) != 64 or not 0 <= self.trust_bps <= 10_000 or not self.policy_id:
                return False
            return verify(bytes.fromhex(self.validator), bytes.fromhex(self.id), bytes.fromhex(self.signature))
        except (ValueError, TypeError):
            return False

    def to_dict(self) -> Dict[str, Any]:
        return {**self.header(), "id": self.id, "signature": self.signature}


def sign_verdict(validator_secret: bytes, receipt_id: str, trust_bps: int,
                 policy_id: str = "default", timestamp: int = 0) -> TrustVerdict:
    if not isinstance(trust_bps, int) or isinstance(trust_bps, bool) or not 0 <= trust_bps <= 10_000:
        raise ChannelError("trust_bps out of range")
    v = TrustVerdict(validator=public_key(validator_secret).hex(), receipt_id=receipt_id,
                     trust_bps=trust_bps, policy_id=policy_id, timestamp=timestamp)
    return TrustVerdict(**{**v.__dict__, "signature": sign(validator_secret, bytes.fromhex(v.id)).hex()})


# ---------------------------------------------------------------------------
# Merkle batch tree (domain-separated leaves and inner nodes)
# ---------------------------------------------------------------------------
def _leaf(receipt_id: str) -> bytes:
    return sha256(b"\x00" + bytes.fromhex(receipt_id))


def _node(left: bytes, right: bytes) -> bytes:
    return sha256(b"\x01" + left + right)


def _levels(ids: Sequence[str]) -> List[List[bytes]]:
    if not ids:
        raise ChannelError("empty batch")
    level = [_leaf(i) for i in ids]
    levels = [level]
    while len(level) > 1:
        nxt: List[bytes] = []
        for i in range(0, len(level) - 1, 2):
            nxt.append(_node(level[i], level[i + 1]))
        if len(level) % 2 == 1:
            nxt.append(level[-1])        # odd leaf carried up unchanged
        levels.append(nxt)
        level = nxt
    return levels


def batch_root(receipts: Iterable[Receipt]) -> str:
    """Merkle root over the batch ordered by receipt id (deterministic)."""
    ids = sorted({r.id for r in receipts})
    return _levels(ids)[-1][0].hex()


def inclusion_proof(receipts: Iterable[Receipt], receipt_id: str) -> List[str]:
    """Sibling hashes (hex, bottom-up) proving receipt_id is in the batch.

    A carried (unpaired) position is recorded as an empty string "" so the
    proof is indexed by tree level.
    """
    ids = sorted({r.id for r in receipts})
    if receipt_id not in ids:
        raise ChannelError("receipt not in batch")
    idx = ids.index(receipt_id)
    proof: List[str] = []
    for level in _levels(ids)[:-1]:
        if idx % 2 == 0:
            proof.append(level[idx + 1].hex() if idx + 1 < len(level) else "")
        else:
            proof.append(level[idx - 1].hex())
        idx //= 2
    return proof


def verify_inclusion(receipt_id: str, proof: Sequence[str], root: str, leaf_count: int,
                     index: Optional[int] = None) -> bool:
    """Recompute the Merkle root from a receipt id + level-indexed proof.

    `leaf_count` is the batch size (determines odd-node carry handling); `index`
    is the receipt's position in the id-sorted batch, or None to try all positions.
    """
    if leaf_count < 1 or not isinstance(receipt_id, str) or len(receipt_id) != 64:
        return False
    try:
        leaf = _leaf(receipt_id)
        depth = len(proof)
        expected_depth = 0
        size = leaf_count
        while size > 1:
            size = (size + 1) // 2
            expected_depth += 1
        if depth != expected_depth:
            return False
        positions = [index] if index is not None else range(leaf_count)
        for p0 in positions:
            h = leaf
            pos, size = p0, leaf_count
            ok = True
            for lvl in range(depth):
                sib = proof[lvl]
                if pos % 2 == 0:
                    if pos + 1 < size:
                        if not sib:
                            ok = False
                            break
                        h = _node(h, bytes.fromhex(sib))
                    elif sib != "":
                        ok = False
                        break
                else:
                    if not sib:
                        ok = False
                        break
                    h = _node(bytes.fromhex(sib), h)
                pos //= 2
                size = (size + 1) // 2
            if ok and pos == 0 and size == 1 and h.hex() == root:
                return True
        return False
    except (ValueError, ChannelError):
        return False


def verify_batch(receipts: Sequence[Receipt], root: str) -> bool:
    receipts = list(receipts)
    if not receipts or not all(r.verify() for r in receipts):
        return False
    if len(receipts) > MAX_BATCH:
        return False
    return batch_root(receipts) == root


class InteractionRollup:
    """Collects signed receipts off-chain and anchors batches into the XYZ ledger."""

    def __init__(self, rewards: Optional[InteractionRewards] = None,
                 namespace: str = "rollup", relation: str = "interactions",
                 max_pending: int = MAX_PENDING, max_batch: int = MAX_BATCH,
                 validators: Optional[Iterable[str]] = None, require_verdicts: bool = False) -> None:
        self.rewards = rewards
        self.namespace = namespace
        self.relation = relation
        self.max_pending = max_pending
        self.max_batch = max_batch
        self.validators: Optional[set] = set(validators) if validators is not None else None
        self.require_verdicts = require_verdicts
        self.pending: List[Receipt] = []
        self._pending_trust: Dict[str, int] = {}      # receipt id -> trust (bps)
        self._pending_verdict: Dict[str, str] = {}    # receipt id -> TrustVerdict id (authenticated evidence)
        self._seen: set[str] = set()
        self._anchored: Dict[str, str] = {}           # receipt id -> batch node id (lock)
        self._last_nonce: Dict[str, int] = {}
        self.batches: List[Dict[str, Any]] = []

    # ---- off-chain submission -----------------------------------------
    def submit(self, receipt: Receipt, trust_bps: int = 10_000,
               verdict: Optional[TrustVerdict] = None) -> bool:
        """Validate a receipt and queue it with a trust assessment.

        Preferred: pass a signed `TrustVerdict` from an authorised validator
        (`verdict=`). If `validators` is configured the verdict's validator must
        be a member; if `require_verdicts` is True an unsigned operator-supplied
        `trust_bps` is refused. `trust_bps` alone remains for local/test use and
        is labelled as operator-supplied. Returns False if rejected (no state change).
        """
        if verdict is not None:
            if not verdict.verify() or verdict.receipt_id != receipt.id:
                return False
            if self.validators is not None and verdict.validator not in self.validators:
                return False
            trust_bps = verdict.trust_bps
        elif self.require_verdicts:
            return False
        if not isinstance(trust_bps, int) or isinstance(trust_bps, bool) or not 0 <= trust_bps <= 10_000:
            return False
        if not receipt.verify():
            return False
        if receipt.id in self._seen:
            return False                                  # replay / duplicate / already queued
        last = self._last_nonce.get(receipt.actor, -1)
        if receipt.nonce <= last:
            return False                                  # stale or out-of-order nonce
        if len(self.pending) >= self.max_pending:
            raise ChannelError("pending queue full (bounded resource limit)")
        self._seen.add(receipt.id)
        self._last_nonce[receipt.actor] = receipt.nonce
        self.pending.append(receipt)
        self._pending_trust[receipt.id] = trust_bps
        if verdict is not None:
            self._pending_verdict[receipt.id] = verdict.id
        return True

    def submit_many(self, receipts: Iterable[Receipt], trust_bps: int = 10_000) -> int:
        return sum(1 for r in receipts if self.submit(r, trust_bps))

    def submit_with_verdict(self, receipt: Receipt, verdict: TrustVerdict) -> bool:
        return self.submit(receipt, verdict=verdict)

    # ---- anchoring -----------------------------------------------------
    def anchor(self, ledger: Ledger, secret: bytes, coordinate: Optional[Coordinate] = None,
               *, timestamp: int = 0, parents: Sequence[str] = (),
               references: Sequence[str] = ()) -> BlockNode:
        """Commit the pending receipts as one `interaction-batch` node.

        Atomicity: the batch node is added to the ledger first; only if that
        succeeds are rewards recorded. Receipts are locked against re-anchoring
        for the lifetime of the rollup (and across persistence).
        """
        if not self.pending:
            raise ChannelError("nothing to anchor")
        if len(self.pending) > self.max_batch:
            raise ChannelError("batch too large (bounded resource limit)")
        receipts = sorted(self.pending, key=lambda r: r.id)
        if any(r.id in self._anchored for r in receipts):
            raise ChannelError("receipt already anchored")
        root = batch_root(receipts)
        counts: Dict[str, int] = {}
        for r in receipts:
            counts[r.action] = counts.get(r.action, 0) + 1
        if coordinate is None:
            coordinate = Coordinate(ledger.next_x(), self.namespace, self.relation)
        node = BlockNode.create(
            coordinate, kind="interaction-batch", parents=parents, references=references,
            content_root=root, timestamp=timestamp,
            payload={"batch_root": root, "count": len(receipts), "actions": counts,
                     "receipt_ids": sorted(r.id for r in receipts)[:64], "domain": DOMAIN,
                     "verdict_ids": sorted(self._pending_verdict.get(r.id, "") for r in receipts)},
            secret=secret,
        )
        ledger.add(node)                    # may raise -> nothing below runs
        issued: Dict[str, int] = {}
        if self.rewards is not None:
            for r in receipts:
                got = self.rewards.record(r.actor, r.action, self._pending_trust.get(r.id, 10_000))
                issued[r.actor] = issued.get(r.actor, 0) + got.atomic
        for r in receipts:
            self._anchored[r.id] = node.id
            self._pending_trust.pop(r.id, None)
            self._pending_verdict.pop(r.id, None)
        self.batches.append({"root": root, "node_id": node.id, "count": len(receipts),
                             "actions": counts, "rewards": issued})
        self.pending = []
        return node

    # ---- persistence ---------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        return {
            "namespace": self.namespace, "relation": self.relation,
            "pending": [{**r.to_dict(), "trust_bps": self._pending_trust.get(r.id, 10_000),
                         "verdict_id": self._pending_verdict.get(r.id, "")} for r in self.pending],
            "seen": sorted(self._seen), "anchored": self._anchored,
            "last_nonce": self._last_nonce, "batches": self.batches,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any], rewards: Optional[InteractionRewards] = None) -> "InteractionRollup":
        ru = cls(rewards=rewards, namespace=d.get("namespace", "rollup"), relation=d.get("relation", "interactions"))
        for p in d.get("pending", []):
            r = Receipt.from_dict(p)
            ru.pending.append(r)
            ru._pending_trust[r.id] = int(p.get("trust_bps", 10_000))
            if p.get("verdict_id"):
                ru._pending_verdict[r.id] = str(p["verdict_id"])
        ru._seen = set(d.get("seen", []))
        ru._anchored = {k: str(v) for k, v in d.get("anchored", {}).items()}
        ru._last_nonce = {k: int(v) for k, v in d.get("last_nonce", {}).items()}
        ru.batches = list(d.get("batches", []))
        return ru

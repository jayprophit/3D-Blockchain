"""Interaction rollup: batch high-frequency signed actions off-chain and anchor them.

A ledger cannot price every like, view, comment or game tick. This module
implements the "rollup for social/game micro-interactions" pattern:

    receipts (signed, off-chain, cheap, instant)
        -> InteractionRollup.submit(receipt)       # verifies sig + replay protection
        -> InteractionRollup.anchor(ledger, ...)   # one signed BlockNode per batch
        -> rewards.record(actor, action, trust)    # capped emission (economy.py)

Each `Receipt` is an Ed25519-signed statement by an actor:
    "at time T, nonce N, I did <action> on <target>".

The ledger stores only the batch root (SHA-256 over sorted receipt ids), the
counts, and the rewards issued. Anyone can re-verify the receipts against the
root with `verify_batch(receipts, root)` — the same commit-don't-embed rule used
for Nostr anchoring (see `genesis3d/nostr.py`).

Prototype only: single-process, no fee market, no challenge window.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .crypto import hash_obj, public_key, sign, verify
from .economy import InteractionRewards
from .graph import BlockNode, Coordinate, Ledger

VALID_KINDS = tuple(InteractionRewards.WEIGHTS_BPS.keys())


class ChannelError(ValueError):
    pass


@dataclass(frozen=True)
class Receipt:
    id: str
    actor: str            # hex Ed25519 public key
    action: str           # one of economy.InteractionRewards.WEIGHTS_BPS keys
    target: str           # subject: content cid, site id, post id, match id …
    nonce: int
    timestamp: int
    trust_bps: int = 10_000   # validated contribution score 0..10000 (anti-fraud)
    signature: str = ""

    def header(self) -> Dict[str, Any]:
        return {"actor": self.actor, "action": self.action, "target": self.target,
                "nonce": self.nonce, "timestamp": self.timestamp, "trust_bps": self.trust_bps}

    def verify(self) -> bool:
        if not self.signature or hash_obj(self.header()) != self.id:
            return False
        try:
            return verify(bytes.fromhex(self.actor), bytes.fromhex(self.id), bytes.fromhex(self.signature))
        except ValueError:
            return False


def sign_receipt(secret: bytes, action: str, target: str, nonce: int, timestamp: int = 0,
                 trust_bps: int = 10_000) -> Receipt:
    """Create a signed receipt. `nonce` must strictly increase per actor."""
    if action not in VALID_KINDS:
        raise ChannelError(f"unknown action kind: {action}")
    if not 0 <= trust_bps <= 10_000:
        raise ChannelError("trust_bps out of range")
    if not isinstance(nonce, int) or nonce < 0:
        raise ChannelError("nonce must be a non-negative integer")
    actor = public_key(secret).hex()
    header = {"actor": actor, "action": action, "target": target,
              "nonce": nonce, "timestamp": timestamp, "trust_bps": trust_bps}
    rid = hash_obj(header)
    return Receipt(id=rid, actor=actor, action=action, target=target, nonce=nonce,
                   timestamp=timestamp, trust_bps=trust_bps,
                   signature=sign(secret, bytes.fromhex(rid)).hex())


def batch_root(receipts: Iterable[Receipt]) -> str:
    """Commitment over a batch: SHA-256 of sorted, unique receipt ids."""
    h = hashlib.sha256()
    for rid in sorted({r.id for r in receipts}):
        h.update(bytes.fromhex(rid))
    return h.hexdigest()


def verify_batch(receipts: Sequence[Receipt], root: str) -> bool:
    receipts = list(receipts)
    if not receipts or not all(r.verify() for r in receipts):
        return False
    return batch_root(receipts) == root


class InteractionRollup:
    """Collects signed receipts off-chain and anchors batches into the XYZ ledger."""

    def __init__(self, rewards: Optional[InteractionRewards] = None,
                 namespace: str = "rollup", relation: str = "interactions") -> None:
        self.rewards = rewards
        self.namespace = namespace
        self.relation = relation
        self.pending: List[Receipt] = []
        self._seen: set[str] = set()
        self._last_nonce: Dict[str, int] = {}
        self.batches: List[Dict[str, Any]] = []   # {root, node_id, count, rewards: {actor: atomic}}

    # ---- off-chain submission -----------------------------------------
    def submit(self, receipt: Receipt) -> bool:
        """Validate a receipt and queue it. Returns False if rejected (no-op)."""
        if not receipt.verify():
            return False
        if receipt.id in self._seen:
            return False                          # replay
        last = self._last_nonce.get(receipt.actor, -1)
        if receipt.nonce <= last:
            return False                          # out-of-order / replay per actor
        self._seen.add(receipt.id)
        self._last_nonce[receipt.actor] = receipt.nonce
        self.pending.append(receipt)
        return True

    def submit_many(self, receipts: Iterable[Receipt]) -> int:
        return sum(1 for r in receipts if self.submit(r))

    # ---- anchoring -----------------------------------------------------
    def anchor(self, ledger: Ledger, secret: bytes, coordinate: Optional[Coordinate] = None,
               *, timestamp: int = 0, parents: Sequence[str] = (),
               references: Sequence[str] = ()) -> BlockNode:
        """Commit the pending receipts as one `interaction-batch` node.

        Also computes and records interaction rewards (if a reward engine is
        attached) — capped per actor and per epoch by `economy.InteractionRewards`.
        The pending queue is cleared on success.
        """
        if not self.pending:
            raise ChannelError("nothing to anchor")
        receipts = list(self.pending)
        root = batch_root(receipts)
        counts: Dict[str, int] = {}
        for r in receipts:
            counts[r.action] = counts.get(r.action, 0) + 1
        if coordinate is None:
            x = max((n.coordinate.x for n in ledger.nodes.values()), default=-1) + 1
            coordinate = Coordinate(x, self.namespace, self.relation)
        node = BlockNode.create(
            coordinate, kind="interaction-batch", parents=parents, references=references,
            content_root=root, timestamp=timestamp,
            payload={"batch_root": root, "count": len(receipts), "actions": counts,
                     "receipt_ids": sorted(r.id for r in receipts)[:64]},
            secret=secret,
        )
        ledger.add(node)
        issued: Dict[str, int] = {}
        if self.rewards is not None:
            for r in receipts:
                got = self.rewards.record(r.actor, r.action, r.trust_bps)
                issued[r.actor] = issued.get(r.actor, 0) + got.atomic
        self.batches.append({"root": root, "node_id": node.id, "count": len(receipts), "rewards": issued})
        self.pending = []
        return node

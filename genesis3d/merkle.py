"""Generic domain-separated Merkle tree with inclusion proofs.

Leaves:  SHA-256(0x00 || item_bytes)
Nodes:   SHA-256(0x01 || left || right)
Odd last node is carried up unchanged (recorded as "" in level-indexed proofs).

Used by transaction/state roots (tx.py), edge batches (edges.py) and anywhere a
commitment over an ordered list of items is needed.
"""
from __future__ import annotations

from typing import List, Optional, Sequence

from .crypto import sha256

EMPTY_ROOT = "0" * 64


def _leaf(item: bytes) -> bytes:
    return sha256(b"\x00" + item)


def _node(left: bytes, right: bytes) -> bytes:
    return sha256(b"\x01" + left + right)


def _levels(items: Sequence[bytes]) -> List[List[bytes]]:
    level = [_leaf(i) for i in items]
    levels = [level]
    while len(level) > 1:
        nxt: List[bytes] = []
        for i in range(0, len(level) - 1, 2):
            nxt.append(_node(level[i], level[i + 1]))
        if len(level) % 2 == 1:
            nxt.append(level[-1])
        levels.append(nxt)
        level = nxt
    return levels


def merkle_root(items: Sequence[bytes]) -> str:
    if not items:
        return EMPTY_ROOT
    return _levels(list(items))[-1][0].hex()


def inclusion_proof(items: Sequence[bytes], index: int) -> List[str]:
    if not 0 <= index < len(items):
        raise ValueError("index out of range")
    proof: List[str] = []
    idx = index
    for level in _levels(list(items))[:-1]:
        if idx % 2 == 0:
            proof.append(level[idx + 1].hex() if idx + 1 < len(level) else "")
        else:
            proof.append(level[idx - 1].hex())
        idx //= 2
    return proof


def verify_inclusion(item: bytes, proof: Sequence[str], root: str, count: int,
                     index: Optional[int] = None) -> bool:
    """Verify that `item` is the leaf at `index` (or any index when None) of a tree of `count` leaves."""
    if count < 1:
        return False
    size, depth = count, 0
    while size > 1:
        size = (size + 1) // 2
        depth += 1
    if len(proof) != depth:
        return False
    leaf = _leaf(item)
    positions = [index] if index is not None else range(count)
    try:
        for p0 in positions:
            if p0 is None or not 0 <= p0 < count:
                continue
            h, pos, size, ok = leaf, p0, count, True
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
    except ValueError:
        return False

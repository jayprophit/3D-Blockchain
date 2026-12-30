"""Nostr bridge for the Genesis 3D Blockchain prototype.

Nostr ("Notes and Other Stuff Transmitted by Relays") is NOT a blockchain: it is
a signed-event protocol. Clients sign JSON events with secp256k1 Schnorr
signatures (BIP-340); relays store and forward them; there is no global state,
no ordering guarantee and no consensus.

This module lets a Genesis node:
  * create and verify NIP-01 Nostr events (real secp256k1 / BIP-340 signatures),
  * compute a deterministic *anchor root* over a batch of events,
  * publish that root as a signed XYZ-ledger BlockNode (so relay events get a
    timestamped commitment on the 3D ledger without moving their bytes on-chain),
  * verify a batch of Nostr events against such an anchor.

Prototype note: pure-Python secp256k1 is not constant-time; production nodes
must use libsecp256k1.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .graph import BlockNode, Coordinate, Ledger

# ---------------------------------------------------------------------------
# secp256k1 + BIP-340 Schnorr (x-only keys)
# ---------------------------------------------------------------------------
_P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_G = (
    0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
    0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8,
)


def _inv(a: int, m: int) -> int:
    return pow(a, m - 2, m)


def _point_add(p1: Optional[Tuple[int, int]], p2: Optional[Tuple[int, int]]) -> Optional[Tuple[int, int]]:
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2 and (y1 + y2) % _P == 0:
        return None
    if p1 == p2:
        lam = (3 * x1 * x1) * _inv(2 * y1, _P) % _P
    else:
        lam = (y2 - y1) * _inv(x2 - x1, _P) % _P
    x3 = (lam * lam - x1 - x2) % _P
    y3 = (lam * (x1 - x3) - y1) % _P
    return (x3, y3)


def _point_mul(pt: Optional[Tuple[int, int]], k: int) -> Optional[Tuple[int, int]]:
    result: Optional[Tuple[int, int]] = None
    addend = pt
    k %= _N
    while k > 0:
        if k & 1:
            result = _point_add(result, addend)
        addend = _point_add(addend, addend)
        k >>= 1
    return result


def _lift_x(x: int) -> Optional[Tuple[int, int]]:
    """BIP-340 lift_x: point with even y for x, or None if x is not on the curve."""
    if x >= _P:
        return None
    y_sq = (pow(x, 3, _P) + 7) % _P
    y = pow(y_sq, (_P + 1) // 4, _P)
    if pow(y, 2, _P) != y_sq:
        return None
    return (x, y if y % 2 == 0 else _P - y)


def _tagged_hash(tag: str, msg: bytes) -> bytes:
    t = hashlib.sha256(tag.encode()).digest()
    return hashlib.sha256(t + t + msg).digest()


def _xor(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def schnorr_pubkey(secret_key: int) -> bytes:
    """x-only public key (32 bytes) for a secret key."""
    pt = _point_mul(_G, secret_key)
    if pt is None:
        raise ValueError("invalid secret key")
    return pt[0].to_bytes(32, "big")


def schnorr_sign(secret_key: int, msg: bytes, aux_rand: bytes = b"\x00" * 32) -> bytes:
    """BIP-340 deterministic Schnorr signature over a 32-byte message."""
    if len(msg) != 32:
        raise ValueError("message must be 32 bytes")
    if len(aux_rand) != 32:
        raise ValueError("aux_rand must be 32 bytes")
    if not 1 <= secret_key < _N:
        raise ValueError("secret key out of range")
    d0 = secret_key
    pt = _point_mul(_G, d0)
    if pt is None:
        raise ValueError("invalid secret key")
    d = d0 if pt[1] % 2 == 0 else _N - d0
    pk_x = pt[0]
    t = d ^ int.from_bytes(_tagged_hash("BIP0340/aux", aux_rand), "big")
    rand = _tagged_hash("BIP0340/nonce", t.to_bytes(32, "big") + pk_x.to_bytes(32, "big") + msg)
    k0 = int.from_bytes(rand, "big") % _N
    if k0 == 0:
        raise RuntimeError("nonce is zero")
    R = _point_mul(_G, k0)
    assert R is not None
    k = k0 if R[1] % 2 == 0 else _N - k0
    rx = R[0].to_bytes(32, "big")
    e = int.from_bytes(_tagged_hash("BIP0340/challenge", rx + pk_x.to_bytes(32, "big") + msg), "big") % _N
    s = (k + e * d) % _N
    if not s:
        raise RuntimeError("signature is zero")
    return rx + s.to_bytes(32, "big")


def schnorr_verify(pubkey_x: bytes, msg: bytes, sig: bytes) -> bool:
    """BIP-340 verification. Returns False for malformed inputs."""
    if len(pubkey_x) != 32 or len(msg) != 32 or len(sig) != 64:
        return False
    P_pt = _lift_x(int.from_bytes(pubkey_x, "big"))
    if P_pt is None:
        return False
    r = int.from_bytes(sig[:32], "big")
    s = int.from_bytes(sig[32:], "big")
    if r >= _P or s >= _N:
        return False
    e = int.from_bytes(_tagged_hash("BIP0340/challenge", sig[:32] + pubkey_x + msg), "big") % _N
    R = _point_add(_point_mul(_G, s), _point_mul(P_pt, _N - e))
    if R is None or R[1] % 2 != 0 or R[0] != r:
        return False
    return True


# ---------------------------------------------------------------------------
# NIP-01 events
# ---------------------------------------------------------------------------
def _event_json(pubkey: str, created_at: int, kind: int, tags: Sequence[Sequence[str]], content: str) -> str:
    """NIP-01 serialisation: [0,pubkey,created_at,kind,tags,content] with no whitespace."""
    return json.dumps([0, pubkey, created_at, kind, [list(t) for t in tags], content],
                      separators=(",", ":"), ensure_ascii=False)


def event_id(pubkey: str, created_at: int, kind: int, tags: Sequence[Sequence[str]], content: str) -> str:
    return hashlib.sha256(_event_json(pubkey, created_at, kind, tags, content).encode("utf-8")).hexdigest()


def sign_event(secret_key: int, created_at: int, kind: int, tags: Sequence[Sequence[str]],
               content: str, aux_rand: bytes = b"\x00" * 32) -> Dict[str, Any]:
    """Create a NIP-01 signed event."""
    pk = schnorr_pubkey(secret_key).hex()
    eid = event_id(pk, created_at, kind, tags, content)
    sig = schnorr_sign(secret_key, bytes.fromhex(eid), aux_rand).hex()
    return {"id": eid, "pubkey": pk, "created_at": created_at, "kind": kind,
            "tags": [list(t) for t in tags], "content": content, "sig": sig}


def verify_event(event: Dict[str, Any]) -> bool:
    try:
        eid = event_id(event["pubkey"], int(event["created_at"]), int(event["kind"]),
                       event.get("tags", []), event["content"])
        if eid != event["id"]:
            return False
        return schnorr_verify(bytes.fromhex(event["pubkey"]), bytes.fromhex(eid), bytes.fromhex(event["sig"]))
    except (KeyError, ValueError, TypeError):
        return False


# Common NIP-01 kinds used by Genesis
KIND_METADATA = 0          # profile metadata
KIND_NOTE = 1              # short text note / post
KIND_CONTACTS = 3          # follow graph
KIND_DELETE = 5            # delete request (relays may ignore)
KIND_REACTION = 7          # like / reaction
KIND_CHANNEL = 42          # public channel (NIP-28)
KIND_ANCHOR = 30078        # parameterized replaceable app data (NIP-78): genesis anchors

# ---------------------------------------------------------------------------
# Anchoring: commit a batch of relay events to the XYZ ledger
# ---------------------------------------------------------------------------
def anchor_root(events: Iterable[Dict[str, Any]]) -> str:
    """Deterministic 32-byte hex commitment over the set of event ids (sorted, unique)."""
    ids = sorted({e["id"] for e in events})
    h = hashlib.sha256()
    for eid in ids:
        h.update(bytes.fromhex(eid))
    return h.hexdigest()


def verify_against_anchor(events: Iterable[Dict[str, Any]], root: str) -> bool:
    events = list(events)
    if not all(verify_event(e) for e in events):
        return False
    return anchor_root(events) == root


def anchor_events(ledger: Ledger, events: Sequence[Dict[str, Any]], *, secret: bytes,
                  coordinate: Coordinate, relays: Sequence[str] = (), timestamp: int = 0,
                  parents: Sequence[str] = (), references: Sequence[str] = ()) -> BlockNode:
    """Anchor a batch of verified Nostr events into the ledger as one signed node.

    The node stores only the anchor root (not the events themselves); the events
    stay on relays and are verified by recomputing `anchor_root`.
    """
    events = list(events)
    if not events:
        raise ValueError("no events to anchor")
    bad = [e.get("id", "?") for e in events if not verify_event(e)]
    if bad:
        raise ValueError(f"invalid nostr event(s): {bad[:3]}")
    root = anchor_root(events)
    node = BlockNode.create(
        coordinate, kind="nostr-anchor", parents=parents, references=references,
        content_root=root, timestamp=timestamp,
        payload={"nostr_anchor": root, "count": len(events), "relays": list(relays),
                 "event_ids": sorted({e["id"] for e in events})[:64]},
        secret=secret,
    )
    ledger.add(node)
    return node

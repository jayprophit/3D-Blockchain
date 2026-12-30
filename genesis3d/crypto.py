"""Cryptography primitives for the Genesis 3D Blockchain prototype.

- Canonical JSON encoding (deterministic byte representation).
- SHA-256 hashing helpers.
- Pure-Python Ed25519 (RFC 8032 reference algorithm) for real signatures.

Prototype note: this is correct RFC 8032 Ed25519, but pure Python is not
constant-time. Production nodes must use a vetted native library.
"""
from __future__ import annotations

import functools
import hashlib
import json
import secrets
from typing import Any, Tuple

# ---------------------------------------------------------------------------
# Canonical encoding / hashing
# ---------------------------------------------------------------------------

def canonical_json(obj: Any) -> bytes:
    """Deterministic JSON: sorted keys, no whitespace, UTF-8.

    Integers are exact; floats are rejected because they are not deterministic
    across platforms and never belong in consensus data.
    """
    def _check(v: Any) -> None:
        if isinstance(v, float):
            raise TypeError("floats are not allowed in canonical consensus data; use Amount")
        if isinstance(v, dict):
            for k, x in v.items():
                if not isinstance(k, str):
                    raise TypeError("canonical JSON keys must be strings")
                _check(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                _check(x)

    _check(obj)
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256(data: bytes | str) -> bytes:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).digest()


def hash_obj(obj: Any) -> str:
    """Hex SHA-256 of the canonical encoding of obj."""
    return sha256(canonical_json(obj)).hex()


# ---------------------------------------------------------------------------
# Ed25519 (RFC 8032, pure Python reference implementation)
# ---------------------------------------------------------------------------
_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _inv(x: int) -> int:
    return pow(x, _P - 2, _P)


def _xrecover(y: int) -> int:
    xx = (y * y - 1) * _inv(_D * y * y + 1)
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P != 0:
        x = x * _I % _P
    if x % 2 != 0:
        x = _P - x
    return x


_BY = 4 * _inv(5) % _P
_B = (_xrecover(_BY), _BY)


def _edwards(p1: Tuple[int, int], p2: Tuple[int, int]) -> Tuple[int, int]:
    x1, y1 = p1
    x2, y2 = p2
    x3 = (x1 * y2 + x2 * y1) * _inv(1 + _D * x1 * x2 * y1 * y2) % _P
    y3 = (y1 * y2 + x1 * x2) * _inv(1 - _D * x1 * x2 * y1 * y2) % _P
    return (x3, y3)


def _scalarmult(pt: Tuple[int, int], e: int) -> Tuple[int, int]:
    result: Tuple[int, int] = (0, 1)
    addend = pt
    while e > 0:
        if e & 1:
            result = _edwards(result, addend)
        addend = _edwards(addend, addend)
        e >>= 1
    return result


def _encodepoint(pt: Tuple[int, int]) -> bytes:
    x, y = pt
    bits = y | ((x & 1) << 255)
    return bits.to_bytes(32, "little")


def _decodepoint(s: bytes) -> Tuple[int, int]:
    if len(s) != 32:
        raise ValueError("invalid point length")
    y = int.from_bytes(s, "little") & ((1 << 255) - 1)
    if y >= _P:
        raise ValueError("invalid point")
    x = _xrecover(y)
    if (x & 1) != (s[31] >> 7):
        x = _P - x
    return (x, y)


def _clamped_secret(seed: bytes) -> int:
    h = hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a


@functools.lru_cache(maxsize=512)
def public_key(seed: bytes) -> bytes:
    """Derive the 32-byte Ed25519 public key from a 32-byte seed (cached)."""
    return _encodepoint(_scalarmult(_B, _clamped_secret(seed)))


def sign(seed: bytes, msg: bytes) -> bytes:
    """Return a 64-byte Ed25519 signature over msg."""
    h = hashlib.sha512(seed).digest()
    a = _clamped_secret(seed)
    pk = _encodepoint(_scalarmult(_B, a))
    r = int.from_bytes(hashlib.sha512(h[32:] + msg).digest(), "little") % _L
    R = _encodepoint(_scalarmult(_B, r))
    k = int.from_bytes(hashlib.sha512(R + pk + msg).digest(), "little") % _L
    S = (r + k * a) % _L
    return R + S.to_bytes(32, "little")


def verify(pk: bytes, msg: bytes, sig: bytes) -> bool:
    if len(pk) != 32 or len(sig) != 64:
        return False
    try:
        R = _decodepoint(sig[:32])
        A = _decodepoint(pk)
    except ValueError:
        return False
    S = int.from_bytes(sig[32:], "little")
    if S >= _L:
        return False
    k = int.from_bytes(hashlib.sha512(sig[:32] + pk + msg).digest(), "little") % _L
    left = _scalarmult(_B, S)
    right = _edwards(R, _scalarmult(A, k))
    # Compare encoded forms to avoid checking the neutral point edge case
    return _encodepoint(left) == _encodepoint(right)


def new_seed() -> bytes:
    return secrets.token_bytes(32)


def new_keypair() -> Tuple[bytes, bytes]:
    """Return (secret_seed, public_key)."""
    seed = new_seed()
    return seed, public_key(seed)

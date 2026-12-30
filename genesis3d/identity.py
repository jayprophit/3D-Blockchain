"""Identity layer: DIDs, signed DID documents, key rotation, capability tokens.

Implements the L1 layer of the architecture model:

  * ``did:genesis:<hex>`` identifiers derived from an Ed25519 public key,
  * a signed **DID document** that binds: ledger keys (Ed25519), a Nostr npub
    (secp256k1 x-only, optional — different curve, linked by signature not reuse),
    service endpoints (genesis://, https gateway, nostr relay list, webrtc, ipfs),
    and a rotation chain (`previous` hash),
  * **key rotation** signed by the old key over the new document id,
  * **capability tokens** (UCAN-lite): issuer → audience, capability strings,
    validity window, nonce; verified offline.

Prototype only. Pure Ed25519 (see crypto.py). No DID resolution network yet —
resolvers read documents from the ledger namespace ``identities``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .crypto import hash_obj, public_key, sign, verify

DOMAIN_DOC = "genesis3d.did-doc.v1"
DOMAIN_CAP = "genesis3d.capability.v1"


class IdentityError(ValueError):
    pass


def did_from_pubkey(pubkey_hex: str) -> str:
    if len(pubkey_hex) != 64:
        raise IdentityError("public key must be 32-byte hex")
    return "did:genesis:" + pubkey_hex


def _check_services(services: Sequence[Dict[str, str]]) -> List[Dict[str, str]]:
    out = []
    for s in services:
        if not isinstance(s, dict) or not s.get("type") or not s.get("endpoint"):
            raise IdentityError("service needs type and endpoint")
        if not str(s["endpoint"]).startswith(("genesis://", "https://", "http://", "wss://", "ipfs://", "nostr:", "webrtc:")):
            raise IdentityError(f"unsupported service endpoint scheme: {s['endpoint']}")
        out.append({"type": str(s["type"]), "endpoint": str(s["endpoint"])})
    return out


@dataclass(frozen=True)
class IdentityDocument:
    did: str
    ed25519: str                       # hex public key (ledger / site / channel signing)
    nostr_pubkey: Optional[str]        # hex x-only secp256k1 npub key (optional, different curve)
    services: Tuple[Dict[str, str], ...] = ()
    created_at: int = 0
    updated_at: int = 0
    sequence: int = 1
    previous: str = ""                 # previous document id (rotation chain)
    controller: str = ""               # hex key authorised to update (defaults to ed25519)
    signature: str = ""
    rotation_signature: str = ""       # signed by the PREVIOUS controller over this doc's id (rotation only)

    def service_endpoints(self) -> List[Dict[str, str]]:
        return list(self.services)

    def header(self) -> Dict[str, Any]:
        return {"domain": DOMAIN_DOC, "kind": "did-document", "did": self.did, "ed25519": self.ed25519,
                "nostr_pubkey": self.nostr_pubkey, "services": list(self.services),
                "created_at": self.created_at, "updated_at": self.updated_at,
                "sequence": self.sequence, "previous": self.previous, "controller": self.controller}

    @property
    def id(self) -> str:
        return hash_obj(self.header())

    def verify(self) -> bool:
        if self.did != did_from_pubkey(self.ed25519):
            return False
        if self.controller and len(self.controller) != 64:
            return False
        try:
            return verify(bytes.fromhex(self.controller or self.ed25519), bytes.fromhex(self.id),
                          bytes.fromhex(self.signature))
        except ValueError:
            return False

    def to_dict(self) -> Dict[str, Any]:
        return {**self.header(), "id": self.id, "signature": self.signature,
                "rotation_signature": self.rotation_signature}


def create_identity(secret: bytes, *, nostr_pubkey: Optional[str] = None,
                    services: Sequence[Dict[str, str]] = (), timestamp: int = 0) -> IdentityDocument:
    if len(secret) != 32:
        raise IdentityError("secret must be a 32-byte Ed25519 seed")
    if nostr_pubkey is not None and len(nostr_pubkey) != 64:
        raise IdentityError("nostr_pubkey must be a 32-byte x-only hex key")
    pk = public_key(secret).hex()
    doc = IdentityDocument(did=did_from_pubkey(pk), ed25519=pk, nostr_pubkey=nostr_pubkey,
                           services=tuple(_check_services(services)), created_at=timestamp,
                           updated_at=timestamp, sequence=1, previous="", controller=pk)
    return IdentityDocument(**{**doc.__dict__, "signature": sign(secret, bytes.fromhex(doc.id)).hex()})


def update_identity(doc: IdentityDocument, secret: bytes, *, new_secret: Optional[bytes] = None,
                    nostr_pubkey: Optional[str] = None, add_services: Sequence[Dict[str, str]] = (),
                    timestamp: int = 0) -> IdentityDocument:
    """Rotate the key and/or add services. Must be signed by the current controller.

    On key rotation the new document carries TWO signatures: `signature` by the
    new key (ownership of the new key) and `rotation_signature` by the old key
    (authorisation of the hand-over).
    """
    if not doc.verify():
        raise IdentityError("current document is invalid")
    if public_key(secret).hex() != (doc.controller or doc.ed25519):
        raise IdentityError("only the current controller may update the identity")
    new_pk = public_key(new_secret).hex() if new_secret is not None else doc.ed25519
    services = tuple(_check_services(list(doc.services) + list(add_services)))
    base = IdentityDocument(
        did=did_from_pubkey(new_pk), ed25519=new_pk,
        nostr_pubkey=nostr_pubkey if nostr_pubkey is not None else doc.nostr_pubkey,
        services=services, created_at=doc.created_at, updated_at=timestamp,
        sequence=doc.sequence + 1, previous=doc.id, controller=new_pk,
    )
    signing_secret = new_secret if new_secret is not None else secret
    sig = sign(signing_secret, bytes.fromhex(base.id)).hex()
    rot = ""
    if new_pk != doc.ed25519:
        rot = sign(secret, bytes.fromhex(base.id)).hex()
    updated = IdentityDocument(**{**base.__dict__, "signature": sig, "rotation_signature": rot})
    if not verify_rotation(doc, updated):
        raise IdentityError("rotation verification failed")
    return updated


def verify_rotation(old: IdentityDocument, new: IdentityDocument) -> bool:
    """New doc must verify, chain to old by id, increment sequence, and (if the key
    changed) carry a rotation signature by the OLD controller over the new doc id."""
    if not old.verify() or not new.verify():
        return False
    if new.previous != old.id or new.sequence != old.sequence + 1:
        return False
    if new.did == old.did:
        return True
    try:
        return verify(bytes.fromhex(old.controller or old.ed25519), bytes.fromhex(new.id),
                      bytes.fromhex(new.rotation_signature))
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# Capability tokens (UCAN-lite)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class CapabilityToken:
    issuer: str                         # hex Ed25519 public key
    audience: str                       # hex Ed25519 public key
    capabilities: Tuple[str, ...]       # e.g. ("site:edit:<site_id>", "pay:<=1000000")
    not_before: int
    expires: int
    nonce: str
    signature: str = ""

    def header(self) -> Dict[str, Any]:
        return {"domain": DOMAIN_CAP, "kind": "capability", "issuer": self.issuer,
                "audience": self.audience, "capabilities": sorted(self.capabilities),
                "not_before": self.not_before, "expires": self.expires, "nonce": self.nonce}

    @property
    def id(self) -> str:
        return hash_obj(self.header())

    def verify(self, at_time: Optional[int] = None) -> bool:
        try:
            if not verify(bytes.fromhex(self.issuer), bytes.fromhex(self.id), bytes.fromhex(self.signature)):
                return False
        except ValueError:
            return False
        if at_time is not None and not (self.not_before <= at_time < self.expires):
            return False
        return True

    def allows(self, capability: str, at_time: Optional[int] = None) -> bool:
        return self.verify(at_time) and capability in self.capabilities


def issue_capability(issuer_secret: bytes, audience_hex: str, capabilities: Sequence[str], *,
                     not_before: int = 0, expires: int, nonce: Optional[str] = None,
                     ) -> CapabilityToken:
    if len(audience_hex) != 64:
        raise IdentityError("audience must be a 32-byte hex public key")
    if not capabilities or any((not isinstance(c, str)) or not c for c in capabilities):
        raise IdentityError("at least one capability string is required")
    if expires <= not_before:
        raise IdentityError("expires must be after not_before")
    import secrets as _secrets
    tok = CapabilityToken(issuer=public_key(issuer_secret).hex(), audience=audience_hex,
                          capabilities=tuple(capabilities), not_before=not_before, expires=expires,
                          nonce=nonce or _secrets.token_hex(12))
    return CapabilityToken(**{**tok.__dict__, "signature": sign(issuer_secret, bytes.fromhex(tok.id)).hex()})

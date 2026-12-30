"""R3: recursive block / domain manifests (systems within systems).

A **domain root** is a signed, versioned manifest anchored as a ledger node in
the namespace ``domain:<name>``. Its components are content-addressed entries
(kind + content_cid). A component of kind ``manifest`` points at another
manifest id — that is recursion: a domain, app, subsystem, module or data
collection can each be represented by a manifest, nested to arbitrary depth
(subject to resource limits), and shared components are simply the same CID
referenced by several manifests (deduplication).

Updates are new manifest versions (``version`` increments, ``parent`` = previous
manifest id) anchored as new nodes — finalised nodes are never modified.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .crypto import hash_obj, public_key, sign, verify
from .graph import BlockNode, Coordinate, Ledger

DOMAIN_MANIFEST = "genesis3d.manifest.v1"
MAX_COMPONENTS = 512
MAX_DEPTH = 16
MAX_RESOLVED_COMPONENTS = 4096


def _hex(value: Any, length: int) -> bool:
    return (isinstance(value, str) and len(value) == length
            and all(c in "0123456789abcdef" for c in value))


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


class ManifestError(ValueError):
    pass


@dataclass(frozen=True)
class Component:
    path: str
    kind: str            # "file" | "dir" | "manifest" | "service" | "table" | "chunk" | "asset" ...
    content_cid: str     # 64-hex content id, or a manifest id when kind == "manifest"
    version: str = "1"

    def to_dict(self) -> Dict[str, str]:
        return {"path": self.path, "kind": self.kind, "content_cid": self.content_cid, "version": self.version}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Component":
        if not isinstance(d, dict):
            raise ManifestError("component must be an object")
        component = cls(path=d["path"], kind=d["kind"], content_cid=d["content_cid"],
                        version=d.get("version", "1"))
        if not all(_text(v) for v in (component.path, component.kind, component.version)) or not _hex(component.content_cid, 64):
            raise ManifestError("component requires text fields and a canonical SHA-256 content id")
        return component


@dataclass(frozen=True)
class Manifest:
    name: str
    owner: str                      # hex Ed25519 public key
    version: int
    components: Tuple[Component, ...]
    parent: str = ""                # previous manifest id (updates)
    created_at: int = 0
    signature: str = ""

    def header(self) -> Dict[str, Any]:
        return {"domain": DOMAIN_MANIFEST, "kind": "manifest", "name": self.name, "owner": self.owner,
                "version": self.version, "components": [c.to_dict() for c in self.components],
                "parent": self.parent, "created_at": self.created_at}

    @property
    def id(self) -> str:
        return hash_obj(self.header())

    def _valid_header(self) -> bool:
        if (not _text(self.name) or not _hex(self.owner, 64) or type(self.version) is not int
                or self.version < 1 or type(self.created_at) is not int or self.created_at < 0
                or not isinstance(self.components, tuple) or not 1 <= len(self.components) <= MAX_COMPONENTS):
            return False
        if self.version == 1:
            if self.parent != "":
                return False
        elif not _hex(self.parent, 64):
            return False
        for c in self.components:
            if (not isinstance(c, Component) or not all(_text(v) for v in (c.path, c.kind, c.version))
                    or not _hex(c.content_cid, 64)):
                return False
        paths = [c.path for c in self.components]
        return paths == sorted(paths) and len(paths) == len(set(paths))

    def verify(self) -> bool:
        try:
            return (self._valid_header() and _hex(self.signature, 128)
                    and verify(bytes.fromhex(self.owner), bytes.fromhex(self.id), bytes.fromhex(self.signature)))
        except (ValueError, TypeError, AttributeError):
            return False

    def to_dict(self) -> Dict[str, Any]:
        return {**self.header(), "id": self.id, "signature": self.signature}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Manifest":
        if not isinstance(d, dict) or d.get("domain", DOMAIN_MANIFEST) != DOMAIN_MANIFEST or d.get("kind", "manifest") != "manifest":
            raise ManifestError("unexpected manifest representation")
        comps = d.get("components")
        if not isinstance(comps, (list, tuple)) or not 1 <= len(comps) <= MAX_COMPONENTS:
            raise ManifestError("invalid manifest component list")
        m = cls(name=d["name"], owner=d["owner"], version=d["version"],
                components=tuple(Component.from_dict(c) for c in comps), parent=d.get("parent", ""),
                created_at=d.get("created_at", 0), signature=d.get("signature", ""))
        if not m._valid_header() or ("id" in d and d["id"] != m.id):
            raise ManifestError("malformed or inconsistent manifest header")
        return m


def build_manifest(secret: bytes, name: str, components: Sequence[Dict[str, str]], *,
                   version: int = 1, parent: str = "", timestamp: int = 0) -> Manifest:
    if not _text(name) or not isinstance(components, (list, tuple)) or not 1 <= len(components) <= MAX_COMPONENTS:
        raise ManifestError("manifest needs a name and a bounded component sequence")
    try:
        comps = tuple(sorted((Component.from_dict(c) for c in components), key=lambda c: c.path))
    except (KeyError, TypeError, ValueError) as exc:
        raise ManifestError("malformed manifest component") from exc
    base = Manifest(name=name, owner=public_key(secret).hex(), version=version, components=comps,
                    parent=parent, created_at=timestamp)
    if not base._valid_header():
        raise ManifestError("invalid manifest header")
    return Manifest(**{**base.__dict__, "signature": sign(secret, bytes.fromhex(base.id)).hex()})


def update_manifest(secret: bytes, prev: Manifest, components: Sequence[Dict[str, str]],
                    timestamp: int = 0) -> Manifest:
    """New version of a manifest; `parent` links to the previous manifest id."""
    if not prev.verify():
        raise ManifestError("previous manifest invalid")
    if public_key(secret).hex() != prev.owner:
        raise ManifestError("only the owner may update the manifest")
    return build_manifest(secret, prev.name, components, version=prev.version + 1, parent=prev.id, timestamp=timestamp)


def commit_manifest(ledger: Ledger, secret: bytes, manifest: Manifest, *, timestamp: int = 0) -> BlockNode:
    """Anchor a manifest as a domain-root node: y = domain:<name>, z = root:v<version>."""
    if not manifest.verify():
        raise ManifestError("manifest signature invalid")
    if manifest.owner != public_key(secret).hex():
        raise ManifestError("only the owner may commit this manifest")
    if manifest.version > 1:
        prev = manifests_from_ledger(ledger, f"domain:{manifest.name}").get(manifest.parent)
        if prev is None or not _valid_parent(manifest, prev):
            raise ManifestError("manifest parent must be a committed previous version by the same owner")
    node = BlockNode.create(
        Coordinate(ledger.next_x(), f"domain:{manifest.name}", f"root:v{manifest.version}"),
        kind="domain-root", content_root=manifest.id, timestamp=timestamp,
        payload={"manifest": manifest.to_dict()}, secret=secret)
    ledger.add(node)
    return node


def _valid_parent(manifest: Manifest, prev: Manifest) -> bool:
    return (manifest.parent == prev.id and manifest.name == prev.name and manifest.owner == prev.owner
            and manifest.version == prev.version + 1)


def manifests_from_ledger(ledger: Ledger, namespace: Optional[str] = None) -> Dict[str, Manifest]:
    """Rebuild committed manifests with exact owner, namespace and version binding."""
    candidates: Dict[str, Manifest] = {}
    nodes = ledger.namespace(namespace) if namespace else list(ledger.nodes.values())
    for n in nodes:
        if n.kind != "domain-root":
            continue
        try:
            if not n.verify():
                continue
            m = Manifest.from_dict(n.payload["manifest"])
            if (m.verify() and m.id == n.content_root and m.owner == n.proposer
                    and n.coordinate.y == f"domain:{m.name}" and n.coordinate.z == f"root:v{m.version}"):
                candidates[m.id] = m
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    # A valid revision may be encountered before its parent in the input map.
    # Establish chain membership in version order rather than insertion order.
    out: Dict[str, Manifest] = {}
    for m in sorted(candidates.values(), key=lambda item: (item.version, item.id)):
        if m.version == 1 or (m.parent in out and _valid_parent(m, out[m.parent])):
            out[m.id] = m
    return out


def resolve_tree(manifest: Manifest, manifests: Dict[str, Manifest], depth: int = 0,
                 _seen: Optional[set] = None, _budget: Optional[list[int]] = None,
                 _verified: Optional[set] = None) -> Dict[str, Any]:
    """Expand authenticated manifests under both depth and total component limits."""
    if type(depth) is not int or depth < 0 or depth > MAX_DEPTH:
        raise ManifestError("recursion depth exceeded")
    if not isinstance(manifest, Manifest) or not manifest._valid_header():
        raise ManifestError("invalid manifest header")
    _verified = set() if _verified is None else _verified
    if not _hex(manifest.signature, 128):
        raise ManifestError("invalid manifest signature")
    identity = (manifest.id, manifest.signature)
    if identity not in _verified:
        if not manifest.verify():
            raise ManifestError("invalid manifest signature")
        _verified.add(identity)
    _seen = _seen if _seen is not None else set()
    if manifest.id in _seen:
        raise ManifestError("cyclic manifest reference")
    _seen = _seen | {manifest.id}
    _budget = [MAX_RESOLVED_COMPONENTS] if _budget is None else _budget
    _budget[0] -= len(manifest.components)
    if _budget[0] < 0:
        raise ManifestError("manifest expansion component limit exceeded")
    children: List[Dict[str, Any]] = []
    for c in manifest.components:
        entry: Dict[str, Any] = {"path": c.path, "kind": c.kind, "content_cid": c.content_cid, "version": c.version}
        if c.kind == "manifest":
            child = manifests.get(c.content_cid)
            if child is None:
                entry["missing"] = True
            else:
                if not isinstance(child, Manifest) or not child._valid_header() or child.id != c.content_cid:
                    raise ManifestError("manifest reference does not match child content id")
                entry["manifest"] = resolve_tree(child, manifests, depth + 1, _seen, _budget, _verified)
        children.append(entry)
    return {"id": manifest.id, "name": manifest.name, "version": manifest.version,
            "parent": manifest.parent, "components": children}


def shared_components(manifests: Sequence[Manifest]) -> Dict[str, int]:
    """Count how many manifests reference each content cid (dedup / shared building blocks)."""
    counts: Dict[str, int] = {}
    for m in manifests:
        for cid in {c.content_cid for c in m.components}:
            counts[cid] = counts.get(cid, 0) + 1
    return {cid: n for cid, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])) if n > 1}

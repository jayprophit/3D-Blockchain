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
        return cls(path=str(d["path"]), kind=str(d["kind"]), content_cid=str(d["content_cid"]),
                   version=str(d.get("version", "1")))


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

    def verify(self) -> bool:
        try:
            if not self.name or self.version < 1 or not self.components:
                return False
            paths = [c.path for c in self.components]
            if len(paths) != len(set(paths)) or len(paths) > MAX_COMPONENTS:
                return False
            if paths != sorted(paths):
                return False
            for c in self.components:
                if len(c.content_cid) != 64:
                    return False
            return verify(bytes.fromhex(self.owner), bytes.fromhex(self.id), bytes.fromhex(self.signature))
        except (ValueError, TypeError):
            return False

    def to_dict(self) -> Dict[str, Any]:
        return {**self.header(), "id": self.id, "signature": self.signature}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Manifest":
        return cls(name=str(d["name"]), owner=str(d["owner"]), version=int(d["version"]),
                   components=tuple(Component.from_dict(c) for c in d.get("components", [])),
                   parent=str(d.get("parent", "")), created_at=int(d.get("created_at", 0)),
                   signature=str(d.get("signature", "")))


def build_manifest(secret: bytes, name: str, components: Sequence[Dict[str, str]], *,
                   version: int = 1, parent: str = "", timestamp: int = 0) -> Manifest:
    if not name or not components:
        raise ManifestError("manifest needs a name and at least one component")
    comps = tuple(sorted((Component(path=str(c["path"]), kind=str(c["kind"]), content_cid=str(c["content_cid"]),
                                    version=str(c.get("version", "1"))) for c in components),
                         key=lambda c: c.path))
    if len(comps) > MAX_COMPONENTS:
        raise ManifestError("too many components")
    for c in comps:
        if not c.path or len(c.content_cid) != 64:
            raise ManifestError(f"bad component: {c.path}")
    base = Manifest(name=name, owner=public_key(secret).hex(), version=version, components=comps,
                    parent=parent, created_at=timestamp)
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
    node = BlockNode.create(
        Coordinate(ledger.next_x(), f"domain:{manifest.name}", f"root:v{manifest.version}"),
        kind="domain-root", content_root=manifest.id, timestamp=timestamp,
        payload={"manifest": manifest.to_dict()}, secret=secret)
    ledger.add(node)
    return node


def manifests_from_ledger(ledger: Ledger, namespace: Optional[str] = None) -> Dict[str, Manifest]:
    """Rebuild every committed manifest from domain-root nodes (all namespaces or one)."""
    out: Dict[str, Manifest] = {}
    nodes = ledger.namespace(namespace) if namespace else list(ledger.nodes.values())
    for n in nodes:
        if n.kind != "domain-root":
            continue
        try:
            m = Manifest.from_dict(n.payload["manifest"])
        except (KeyError, TypeError, ManifestError):
            continue
        if m.verify() and m.id == n.content_root:
            out[m.id] = m
    return out


def resolve_tree(manifest: Manifest, manifests: Dict[str, Manifest], depth: int = 0,
                 _seen: Optional[set] = None) -> Dict[str, Any]:
    """Recursively expand manifest components of kind 'manifest' into a tree."""
    if depth > MAX_DEPTH:
        raise ManifestError("recursion depth exceeded")
    _seen = _seen if _seen is not None else set()
    if manifest.id in _seen:
        raise ManifestError("cyclic manifest reference")
    _seen = _seen | {manifest.id}
    children: List[Dict[str, Any]] = []
    for c in manifest.components:
        entry: Dict[str, Any] = {"path": c.path, "kind": c.kind, "content_cid": c.content_cid, "version": c.version}
        if c.kind == "manifest":
            child = manifests.get(c.content_cid)
            if child is None:
                entry["missing"] = True
            else:
                entry["manifest"] = resolve_tree(child, manifests, depth + 1, _seen)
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

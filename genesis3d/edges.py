"""3D+ architecture: typed, attributed multidigraph edge records.

Owner correction: X/Y/Z describe aspects of the ledger and do NOT limit the
number, direction or type of connections a block may have. Connections are
**append-only, signed edge records** anchored in the ledger — never edits to a
finalised block. Multiple parallel edges between the same pair are allowed, and
each edge carries a *pipeline* type (canonical, parent, branch, merge, reference,
transaction, verification, consensus, encrypted_data, storage, synchronisation,
processing, smart_contract, identity, nostr, cross_chain, recovery, research, ai,
custom).

Revocation/retirement is a *new* record (same source/target/pipeline/label,
version+1, status revoked|retired) that points at the previous edge id.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import merkle
from .crypto import hash_obj, public_key, sign, verify
from .graph import BlockNode, Coordinate, Ledger

DOMAIN_EDGE = "genesis3d.edge.v1"
PIPELINES = ("canonical", "parent", "branch", "merge", "reference", "transaction", "verification",
             "consensus", "encrypted_data", "storage", "synchronisation", "processing",
             "smart_contract", "identity", "nostr", "cross_chain", "recovery", "research", "ai", "custom")
STATUSES = ("active", "revoked", "retired")


class EdgeError(ValueError):
    pass


@dataclass(frozen=True)
class EdgeRecord:
    id: str
    source: str
    target: str
    pipeline: str
    label: str = ""
    version: int = 1
    status: str = "active"
    previous: str = ""
    created_at: int = 0
    author: str = ""
    signature: str = ""

    def header(self) -> Dict[str, Any]:
        return {"domain": DOMAIN_EDGE, "kind": "edge", "source": self.source, "target": self.target,
                "pipeline": self.pipeline, "label": self.label, "version": self.version,
                "status": self.status, "previous": self.previous, "created_at": self.created_at,
                "author": self.author}

    def verify(self) -> bool:
        try:
            if not self.source or not self.target or self.pipeline not in PIPELINES or self.status not in STATUSES:
                return False
            if self.source == self.target:
                return False
            if hash_obj(self.header()) != self.id:
                return False
            return verify(bytes.fromhex(self.author), bytes.fromhex(self.id), bytes.fromhex(self.signature))
        except (ValueError, TypeError):
            return False

    def to_dict(self) -> Dict[str, Any]:
        return {**self.header(), "id": self.id, "signature": self.signature}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "EdgeRecord":
        return cls(id=str(d["id"]), source=str(d["source"]), target=str(d["target"]), pipeline=str(d["pipeline"]),
                   label=str(d.get("label", "")), version=int(d.get("version", 1)),
                   status=str(d.get("status", "active")), previous=str(d.get("previous", "")),
                   created_at=int(d.get("created_at", 0)), author=str(d["author"]), signature=str(d["signature"]))


def create_edge(secret: bytes, source: str, target: str, pipeline: str, *, label: str = "",
                version: int = 1, status: str = "active", previous: str = "", timestamp: int = 0) -> EdgeRecord:
    if pipeline not in PIPELINES:
        raise EdgeError(f"unknown pipeline: {pipeline}")
    if status not in STATUSES:
        raise EdgeError(f"unknown status: {status}")
    if not source or not target or source == target:
        raise EdgeError("edge needs two distinct non-empty node ids")
    author = public_key(secret).hex()
    base = EdgeRecord(id="", source=source, target=target, pipeline=pipeline, label=label, version=version,
                      status=status, previous=previous, created_at=timestamp, author=author)
    eid = hash_obj(base.header())
    return EdgeRecord(**{**base.__dict__, "id": eid, "signature": sign(secret, bytes.fromhex(eid)).hex()})


def revoke_edge(secret: bytes, edge: EdgeRecord, *, status: str = "revoked", timestamp: int = 0) -> EdgeRecord:
    if not edge.verify():
        raise EdgeError("edge invalid")
    if status not in ("revoked", "retired"):
        raise EdgeError("revocation status must be revoked or retired")
    return create_edge(secret, edge.source, edge.target, edge.pipeline, label=edge.label,
                       version=edge.version + 1, status=status, previous=edge.id, timestamp=timestamp)


class EdgeRegistry:
    """In-memory view over append-only edge records (rebuildable from the ledger)."""

    def __init__(self) -> None:
        self.records: Dict[str, EdgeRecord] = {}

    def add(self, edge: EdgeRecord) -> None:
        if not edge.verify():
            raise EdgeError("edge signature or encoding invalid")
        if edge.id in self.records:
            return
        if edge.previous:
            prev = self.records.get(edge.previous)
            if prev is None:
                raise EdgeError("previous edge version unknown")
            if (prev.source, prev.target, prev.pipeline, prev.label) != (edge.source, edge.target, edge.pipeline, edge.label):
                raise EdgeError("edge version does not match the record it supersedes")
            if edge.version != prev.version + 1:
                raise EdgeError("edge version must increment by 1")
        self.records[edge.id] = edge

    def _chain_key(self, e: EdgeRecord) -> Tuple[str, str, str, str]:
        return (e.source, e.target, e.pipeline, e.label)

    def latest(self) -> Dict[Tuple[str, str, str, str], EdgeRecord]:
        out: Dict[Tuple[str, str, str, str], EdgeRecord] = {}
        for e in self.records.values():
            k = self._chain_key(e)
            if k not in out or e.version > out[k].version:
                out[k] = e
        return out

    def active(self) -> List[EdgeRecord]:
        return sorted((e for e in self.latest().values() if e.status == "active"),
                      key=lambda e: (e.source, e.target, e.pipeline, e.label))

    def edges_between(self, a: str, b: str) -> List[EdgeRecord]:
        """All active edges between a and b, in both directions, any pipeline (parallel allowed)."""
        return [e for e in self.active() if {e.source, e.target} == {a, b}]

    def outgoing(self, node: str) -> List[EdgeRecord]:
        return [e for e in self.active() if e.source == node]

    def incoming(self, node: str) -> List[EdgeRecord]:
        return [e for e in self.active() if e.target == node]

    def by_pipeline(self, pipeline: str) -> List[EdgeRecord]:
        return [e for e in self.active() if e.pipeline == pipeline]

    def degree(self, node: str) -> int:
        """Unrestricted logical degree: active edges touching the node (parallel edges counted)."""
        return sum(1 for e in self.active() if node in (e.source, e.target))

    def neighbours(self, node: str) -> List[str]:
        s = set()
        for e in self.active():
            if e.source == node:
                s.add(e.target)
            elif e.target == node:
                s.add(e.source)
        return sorted(s)

    def anchor(self, ledger: Ledger, secret: bytes, timestamp: int = 0, namespace: str = "edges",
               relation: str = "edge-batch") -> BlockNode:
        """Anchor a commitment over all edge records currently in the registry."""
        if not self.records:
            raise EdgeError("no edges to anchor")
        ids = sorted(self.records)
        root = merkle.merkle_root([bytes.fromhex(i) for i in ids])
        node = BlockNode.create(
            Coordinate(ledger.next_x(), namespace, relation), kind="edge-batch", content_root=root,
            timestamp=timestamp,
            payload={"edge_root": root, "count": len(ids), "edge_ids": ids[:64],
                     "edges": [self.records[i].to_dict() for i in ids[:128]]},
            secret=secret)
        ledger.add(node)
        return node


def index_edges_from_ledger(ledger: Ledger, namespace: str = "edges") -> EdgeRegistry:
    """Rebuild an EdgeRegistry from anchored edge-batch nodes (order-independent)."""
    reg = EdgeRegistry()
    pending: List[EdgeRecord] = []
    for node in ledger.namespace(namespace):
        if node.kind != "edge-batch":
            continue
        for d in (node.payload.get("edges", []) if isinstance(node.payload, dict) else []):
            try:
                pending.append(EdgeRecord.from_dict(d))
            except (KeyError, TypeError, ValueError):
                continue
    while pending:
        progressed = False
        rest: List[EdgeRecord] = []
        for e in pending:
            try:
                reg.add(e)
                progressed = True
            except EdgeError:
                rest.append(e)
        if not progressed:
            break
        pending = rest
    return reg

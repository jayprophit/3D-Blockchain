"""The XYZ graph ledger: coordinates, block nodes and the authenticated DAG.

Handoff sections 2-3: the ledger is a multidimensional graph rather than a
linear chain. Each block/node has

    x = sequence / temporal dimension (int, increasing along `parents` edges)
    y = namespace / application / domain / state dimension (str)
    z = relationship / context / branch / shard dimension (str)

plus explicit `parents` (the chain-like ordering edge) and `references`
(cross-links to any other node), state commitments (`state_root`, `tx_root`,
`content_root`), a proposer public key and an Ed25519 signature over the id.

The 3D visualisation (explorer/index.html) is a *view* over this graph and is
never consensus-critical.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .crypto import hash_obj, public_key, sign, verify

GENESIS_ID = "0" * 64
EMPTY_ROOT = "0" * 64


class LedgerError(ValueError):
    pass


@dataclass(frozen=True)
class Coordinate:
    x: int        # sequence / transaction flow
    y: str        # namespace / application / data domain
    z: str        # relationship / branch / shard

    def __post_init__(self) -> None:
        if isinstance(self.x, bool) or not isinstance(self.x, int) or self.x < 0:
            raise LedgerError("x must be a non-negative integer sequence")
        if not self.y or not isinstance(self.y, str):
            raise LedgerError("y (namespace) must be a non-empty string")
        if not self.z or not isinstance(self.z, str):
            raise LedgerError("z (relationship) must be a non-empty string")


@dataclass(frozen=True)
class BlockNode:
    id: str
    coordinate: Coordinate
    kind: str = "block"
    parents: Tuple[str, ...] = ()
    references: Tuple[str, ...] = ()
    state_root: str = EMPTY_ROOT
    tx_root: str = EMPTY_ROOT
    content_root: str = EMPTY_ROOT
    timestamp: int = 0
    payload: Any = field(default_factory=dict)
    proposer: str = ""       # hex public key
    signature: str = ""      # hex Ed25519 signature over the 32-byte id

    # ---- header / id / signature -------------------------------------
    def header(self) -> Dict[str, Any]:
        return {
            "x": self.coordinate.x,
            "y": self.coordinate.y,
            "z": self.coordinate.z,
            "kind": self.kind,
            "parents": list(self.parents),
            "references": list(self.references),
            "state_root": self.state_root,
            "tx_root": self.tx_root,
            "content_root": self.content_root,
            "timestamp": self.timestamp,
            "payload": self.payload,
            "proposer": self.proposer,
        }

    @classmethod
    def compute_id(cls, header: Dict[str, Any]) -> str:
        return hash_obj(header)

    @classmethod
    def create(
        cls,
        coordinate: Coordinate,
        *,
        kind: str = "block",
        parents: Iterable[str] = (),
        references: Iterable[str] = (),
        state_root: str = EMPTY_ROOT,
        tx_root: str = EMPTY_ROOT,
        content_root: str = EMPTY_ROOT,
        timestamp: int = 0,
        payload: Any = None,
        proposer_hex: Optional[str] = None,
        secret: Optional[bytes] = None,
    ) -> "BlockNode":
        """Build and sign a node. `secret` is the 32-byte Ed25519 seed."""
        if secret is None:
            raise LedgerError("a secret seed is required to sign a node")
        pk = public_key(secret).hex()
        if proposer_hex is not None and proposer_hex != pk:
            raise LedgerError("proposer does not match signing key")
        draft = cls(
            id="",
            coordinate=coordinate,
            kind=kind,
            parents=tuple(parents),
            references=tuple(references),
            state_root=state_root,
            tx_root=tx_root,
            content_root=content_root,
            timestamp=timestamp,
            payload=payload if payload is not None else {},
            proposer=pk,
        )
        nid = cls.compute_id(draft.header())
        sig = sign(secret, bytes.fromhex(nid)).hex()
        return cls(**{**draft.__dict__, "id": nid, "signature": sig})

    def verify(self) -> bool:
        if not self.proposer or not self.signature:
            return False
        if BlockNode.compute_id(self.header()) != self.id:
            return False
        try:
            pk = bytes.fromhex(self.proposer)
            sig = bytes.fromhex(self.signature)
            return verify(pk, bytes.fromhex(self.id), sig)
        except ValueError:
            return False

    # ---- archival serialisation (full fidelity, incl. signature) -------
    def archive(self) -> Dict[str, Any]:
        return {**self.to_dict(), "signature": self.signature}

    @classmethod
    def from_archive(cls, d: Dict[str, Any]) -> "BlockNode":
        return cls(
            id=str(d["id"]),
            coordinate=Coordinate(int(d["x"]), str(d["y"]), str(d["z"])),
            kind=str(d.get("kind", "block")),
            parents=tuple(d.get("parents", ())),
            references=tuple(d.get("references", ())),
            state_root=str(d.get("state_root", EMPTY_ROOT)),
            tx_root=str(d.get("tx_root", EMPTY_ROOT)),
            content_root=str(d.get("content_root", EMPTY_ROOT)),
            timestamp=int(d.get("timestamp", 0)),
            payload=d.get("payload", {}),
            proposer=str(d.get("proposer", "")),
            signature=str(d.get("signature", "")),
        )

    # ---- explorer view ------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "x": self.coordinate.x,
            "y": self.coordinate.y,
            "z": self.coordinate.z,
            "kind": self.kind,
            "parents": list(self.parents),
            "references": list(self.references),
            "content_root": self.content_root,
            "state_root": self.state_root,
            "tx_root": self.tx_root,
            "timestamp": self.timestamp,
            "payload": self.payload,
            "proposer": self.proposer,
        }


class Ledger:
    """In-memory authenticated graph of BlockNodes.

    Prototype only: no persistence, no P2P, no consensus finality.
    """

    def __init__(self) -> None:
        self.nodes: Dict[str, BlockNode] = {}
        self.children: Dict[str, List[str]] = {}
        self.by_namespace: Dict[str, List[str]] = {}
        self.by_relation: Dict[Tuple[str, str], List[str]] = {}
        self._refs_from: Dict[str, List[str]] = {}

    # ---- mutation -----------------------------------------------------
    def add(self, node: BlockNode) -> str:
        if node.id in self.nodes:
            raise LedgerError("duplicate node id")
        if not node.verify():
            raise LedgerError("invalid node: bad id or signature")
        for p in node.parents:
            if p not in self.nodes:
                raise LedgerError(f"unknown parent {p[:12]}…")
            if self.nodes[p].coordinate.x >= node.coordinate.x:
                raise LedgerError("x must increase along parent edges")
        for r in node.references:
            if r not in self.nodes:
                raise LedgerError(f"unknown reference {r[:12]}…")
        self.nodes[node.id] = node
        for p in node.parents:
            self.children.setdefault(p, []).append(node.id)
        for r in node.references:
            self._refs_from.setdefault(r, []).append(node.id)
        self.children.setdefault(node.id, [])
        self.by_namespace.setdefault(node.coordinate.y, []).append(node.id)
        self.by_relation.setdefault((node.coordinate.y, node.coordinate.z), []).append(node.id)
        return node.id

    # ---- queries ------------------------------------------------------
    def get(self, node_id: str) -> BlockNode:
        return self.nodes[node_id]

    def namespace(self, y: str) -> List[BlockNode]:
        """All nodes in namespace y, ordered by x (sequence)."""
        return sorted((self.nodes[i] for i in self.by_namespace.get(y, [])), key=lambda n: n.coordinate.x)

    def relation(self, y: str, z: str) -> List[BlockNode]:
        return sorted((self.nodes[i] for i in self.by_relation.get((y, z), [])), key=lambda n: n.coordinate.x)

    def head(self, y: str) -> Optional[BlockNode]:
        """Highest-sequence node in a namespace."""
        ns = self.by_namespace.get(y)
        if not ns:
            return None
        return max((self.nodes[i] for i in ns), key=lambda n: (n.coordinate.x, n.id))

    def parents_of(self, node_id: str) -> Tuple[str, ...]:
        return self.nodes[node_id].parents

    def children_of(self, node_id: str) -> Tuple[str, ...]:
        return tuple(self.children.get(node_id, []))

    def ancestors(self, node_id: str) -> List[str]:
        """All ancestors reachable through parents and references (BFS, nearest first)."""
        seen: List[str] = []
        visited = {node_id}
        queue = list(self.nodes[node_id].parents) + list(self.nodes[node_id].references)
        while queue:
            cur = queue.pop(0)
            if cur in visited:
                continue
            visited.add(cur)
            seen.append(cur)
            n = self.nodes.get(cur)
            if n is not None:
                queue.extend(n.parents)
                queue.extend(n.references)
        return seen

    def descendants(self, node_id: str) -> List[str]:
        seen: List[str] = []
        visited = {node_id}
        queue = list(self.children.get(node_id, []))
        while queue:
            cur = queue.pop(0)
            if cur in visited:
                continue
            visited.add(cur)
            seen.append(cur)
            queue.extend(self.children.get(cur, []))
        return seen

    def path_between(self, older: str, newer: str) -> Optional[List[str]]:
        """Shortest parent-chain path from newer back to older, or None."""
        if older == newer:
            return [older]
        prev: Dict[str, str] = {}
        queue = [newer]
        visited = {newer}
        while queue:
            cur = queue.pop(0)
            for p in self.parents_of(cur):
                if p in visited:
                    continue
                prev[p] = cur
                if p == older:
                    path = [older]
                    while path[-1] != newer:
                        path.append(prev[path[-1]])
                    return path
                visited.add(p)
                queue.append(p)
        return None

    # ---- ordering, finality helpers -----------------------------------
    def next_x(self) -> int:
        """Next sequence number for a new node in this ledger."""
        return max((n.coordinate.x for n in self.nodes.values()), default=-1) + 1

    def height(self, node_id: str) -> int:
        """Longest parent-chain length from a root to this node (memoised, iterative)."""
        memo: Dict[str, int] = {}

        def h(nid: str) -> int:
            if nid in memo:
                return memo[nid]
            stack = [nid]
            while stack:
                cur = stack[-1]
                if cur in memo:
                    stack.pop()
                    continue
                pending = [p for p in self.nodes[cur].parents if p not in memo]
                if pending:
                    stack.extend(pending)
                    continue
                parents = self.nodes[cur].parents
                memo[cur] = 1 + max((memo[p] for p in parents), default=-1)
                stack.pop()
            return memo[nid]

        return h(node_id)

    def tips(self) -> List[str]:
        """Current leaf nodes (no children): the frontier of the graph."""
        return sorted((nid for nid, kids in self.children.items() if not kids),
                      key=lambda i: (self.nodes[i].coordinate.x, i))

    def causal_order(self) -> List[str]:
        """Deterministic topological order of all nodes.

        Kahn's algorithm; among ready nodes pick the smallest (x, id) so every
        node ranks after all its parents and references. This is the canonical
        order used for state replay and indexing.
        """
        import heapq
        indeg: Dict[str, int] = {nid: 0 for nid in self.nodes}
        for n in self.nodes.values():
            for p in tuple(n.parents) + tuple(n.references):
                if p in indeg:
                    indeg[n.id] += 1
        ready = [(self.nodes[i].coordinate.x, i) for i, d in indeg.items() if d == 0]
        heapq.heapify(ready)
        order: List[str] = []
        while ready:
            _x, nid = heapq.heappop(ready)
            order.append(nid)
            kids = list(self.children.get(nid, []))
            # references do not create children, so scan incoming reference edges lazily:
            # we account for reference in-degree by tracking refs per node once.
            for k in kids:
                indeg[k] -= 1
                if indeg[k] == 0:
                    heapq.heappush(ready, (self.nodes[k].coordinate.x, k))
            for r in self._refs_from.get(nid, ()):
                indeg[r] -= 1
                if indeg[r] == 0:
                    heapq.heappush(ready, (self.nodes[r].coordinate.x, r))
        if len(order) != len(self.nodes):
            raise LedgerError("cycle detected in ledger graph")
        return order

    def verify_integrity(self) -> bool:
        """Re-verify every node, edge invariant and reachability from roots."""
        for n in self.nodes.values():
            if not n.verify():
                return False
            for p in tuple(n.parents) + tuple(n.references):
                if p not in self.nodes:
                    return False
            for p in n.parents:
                if self.nodes[p].coordinate.x >= n.coordinate.x:
                    return False
        roots = [i for i, n in self.nodes.items() if not n.parents]
        visited = set()
        stack = list(roots)
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            stack.extend(self.children.get(cur, []))
        return visited == set(self.nodes)

    # ---- explorer export ----------------------------------------------
    def to_explorer_json(self, limit: int = 400) -> Dict[str, Any]:
        nodes = list(self.nodes.values())[-limit:]
        ids = {n.id for n in nodes}
        out_nodes = []
        links = []
        for n in nodes:
            out_nodes.append({
                "id": n.id[:12],
                "full": n.id,
                "x": n.coordinate.x,
                "y": n.coordinate.y,
                "z": n.coordinate.z,
                "kind": n.kind,
                "payload": n.payload,
            })
            for p in n.parents:
                if p in ids:
                    links.append({"source": p[:12], "target": n.id[:12], "type": "parent"})
            for r in n.references:
                if r in ids:
                    links.append({"source": r[:12], "target": n.id[:12], "type": "reference"})
        return {"nodes": out_nodes, "links": links}

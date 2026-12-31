"""WP-3: authenticated peer messages and ledger synchronisation (in-memory transport).

Prototype P2P layer:

* every message is a signed, domain-separated envelope
  (`genesis3d.p2p.v1`), carrying the sender's Ed25519 public key;
* peers are identified by public key; a node keeps a peer table;
* message types: ``hello`` (announce identity + tip), ``get_nodes`` (request the
  sender's ledger nodes), ``nodes`` (bounded batch of archived nodes);
* `InMemoryNetwork` is a deterministic transport for tests and simulation with
  per-link cuts (network partitions) and byte accounting;
* synchronisation is pull-based and idempotent: `P2PService.request_nodes(peer)`
  asks for missing nodes; received nodes are re-verified by `Ledger.add` and
  invalid ones are rejected and counted.

No sockets here: a TCP/WebSocket transport is a future adapter implementing the
same `send` interface (documented in the checkpoint report).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

from .crypto import canonical_json, hash_obj, public_key, sign, verify
from .graph import BlockNode, Ledger

DOMAIN_P2P = "genesis3d.p2p.v1"
MAX_NODES_PER_MESSAGE = 200
MESSAGE_TYPES = ("hello", "get_nodes", "nodes", "vote")


class P2PError(ValueError):
    pass


@dataclass(frozen=True)
class PeerMessage:
    type: str
    sender: str          # hex Ed25519 public key
    payload: Dict[str, Any]
    timestamp: int = 0
    signature: str = ""

    def header(self) -> Dict[str, Any]:
        return {"domain": DOMAIN_P2P, "kind": "peer-message", "type": self.type, "sender": self.sender,
                "payload": self.payload, "timestamp": self.timestamp}

    @property
    def id(self) -> str:
        return hash_obj(self.header())

    def verify(self) -> bool:
        try:
            if self.type not in MESSAGE_TYPES:
                return False
            return verify(bytes.fromhex(self.sender), bytes.fromhex(self.id), bytes.fromhex(self.signature))
        except (ValueError, TypeError):
            return False

    def to_dict(self) -> Dict[str, Any]:
        return {**self.header(), "id": self.id, "signature": self.signature}

    def wire_size(self) -> int:
        return len(canonical_json(self.to_dict()))


def sign_message(secret: bytes, mtype: str, payload: Dict[str, Any], timestamp: int = 0) -> PeerMessage:
    if mtype not in MESSAGE_TYPES:
        raise P2PError(f"unknown message type: {mtype}")
    base = PeerMessage(type=mtype, sender=public_key(secret).hex(), payload=payload, timestamp=timestamp)
    return PeerMessage(**{**base.__dict__, "signature": sign(secret, bytes.fromhex(base.id)).hex()})


class InMemoryNetwork:
    """Deterministic transport: send(src, dst, message) calls dst's handler."""

    def __init__(self) -> None:
        self.handlers: Dict[str, Callable[[PeerMessage], None]] = {}
        self.cuts: set = set()
        self.bytes_total = 0
        self.messages_total = 0
        self.dropped = 0

    def register(self, peer_id: str, handler: Callable[[PeerMessage], None]) -> None:
        self.handlers[peer_id] = handler

    def cut(self, a: str, b: str) -> None:
        self.cuts.add(frozenset((a, b)))

    def heal(self, a: str, b: str) -> None:
        self.cuts.discard(frozenset((a, b)))

    def send(self, src: str, dst: str, msg: PeerMessage) -> bool:
        if dst not in self.handlers or src == dst or frozenset((src, dst)) in self.cuts:
            self.dropped += 1
            return False
        self.bytes_total += msg.wire_size()
        self.messages_total += 1
        self.handlers[dst](msg)
        return True


class P2PService:
    """Peer table + pull-based ledger sync for one GenesisNode (or bare Ledger)."""

    def __init__(self, node_id: str, ledger: Ledger, secret: bytes, network: InMemoryNetwork) -> None:
        self.node_id = node_id
        self.ledger = ledger
        self.secret = secret
        self.network = network
        self.peers: Dict[str, Dict[str, Any]] = {}     # sender pubkey -> hello payload
        self.synced_nodes = 0
        self.rejected_nodes = 0
        self.invalid_messages = 0
        self.votes: Dict[str, List[Any]] = {}          # block_id -> [Vote]
        network.register(node_id, self._receive)

    def broadcast_vote(self, vote: Any) -> int:
        """Send a signed validator vote to every known peer (vote gossip)."""
        msg = sign_message(self.secret, "vote", {"vote": vote.__dict__})
        sent = 0
        for peer in list(self.peers.values()):
            if self.network.send(self.node_id, peer.get("node_id", ""), msg):
                sent += 1
        return sent

    def collect(self, vset: Any, block_id: str, height: int, view: int = 0) -> Any:
        """Try to form a quorum certificate from the votes received for a block."""
        from .voting import collect_certificate
        return collect_certificate(vset, self.votes.get(block_id, []), block_id, height, view)

    # ---- sending ------------------------------------------------------
    def hello_payload(self) -> Dict[str, Any]:
        return {"node_id": self.node_id, "nodes": len(self.ledger.nodes),
                "tips": len(self.ledger.tips()), "namespaces": sorted(self.ledger.by_namespace.keys())}

    def announce(self, exclude: Tuple[str, ...] = ()) -> int:
        msg = sign_message(self.secret, "hello", self.hello_payload())
        sent = 0
        for peer_id in list(self.network.handlers):
            if peer_id == self.node_id or peer_id in exclude:
                continue
            if self.network.send(self.node_id, peer_id, msg):
                sent += 1
        return sent

    def request_nodes(self, peer_pubkey: str, exclude_ids: List[str] = ()) -> bool:
        if peer_pubkey not in self.peers:
            return False
        msg = sign_message(self.secret, "get_nodes", {"have": list(exclude_ids)[:MAX_NODES_PER_MESSAGE]})
        target = self.peers[peer_pubkey]["node_id"]
        return self.network.send(self.node_id, target, msg)

    def _send_nodes(self, to_pubkey: str, exclude: Optional[set] = None) -> None:
        peer = self.peers.get(to_pubkey)
        if not peer:
            return
        exclude = exclude or set()
        batch = [n.archive() for nid, n in self.ledger.nodes.items() if nid not in exclude][:MAX_NODES_PER_MESSAGE]
        msg = sign_message(self.secret, "nodes", {"nodes": batch})
        self.network.send(self.node_id, peer["node_id"], msg)

    # ---- receiving ----------------------------------------------------
    def _receive(self, msg: PeerMessage) -> None:
        if not msg.verify():
            self.invalid_messages += 1
            return
        if msg.type == "hello":
            is_new = msg.sender not in self.peers
            self.peers[msg.sender] = dict(msg.payload)
            if is_new:
                # reply once so the announcer learns our identity too (no ping-pong)
                reply = sign_message(self.secret, "hello", self.hello_payload())
                self.network.send(self.node_id, msg.payload.get("node_id", ""), reply)
        elif msg.type == "get_nodes":
            have = set(msg.payload.get("have", []))
            self._send_nodes(msg.sender, exclude=have)
        elif msg.type == "vote":
            try:
                from .voting import Vote
                v = Vote(**dict(msg.payload.get("vote", {})))
                if v.verify() and v.validator in self.peers or v.verify():
                    bucket = self.votes.setdefault(v.block_id, [])
                    if all(x.id != v.id for x in bucket):
                        bucket.append(v)
            except (TypeError, ValueError, KeyError):
                self.invalid_messages += 1
        elif msg.type == "nodes":
            for d in msg.payload.get("nodes", [])[:MAX_NODES_PER_MESSAGE]:
                try:
                    node = BlockNode.from_archive(d)
                    if node.id in self.ledger.nodes:
                        continue
                    self.ledger.add(node)          # re-verifies signature, edges, x-order
                    self.synced_nodes += 1
                except (ValueError, KeyError, TypeError):
                    self.rejected_nodes += 1
        else:
            self.invalid_messages += 1

    # ---- sync helper --------------------------------------------------
    def sync_from(self, peer_pubkey: str) -> int:
        """Ask a peer for nodes we don't have; returns number of new nodes applied."""
        before = len(self.ledger.nodes)
        if not self.request_nodes(peer_pubkey, exclude_ids=list(self.ledger.nodes.keys())[:MAX_NODES_PER_MESSAGE]):
            return 0
        return len(self.ledger.nodes) - before

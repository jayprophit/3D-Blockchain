"""GenesisNode — local node facade tying the layers together, with persistence.

Combines: XYZ ledger + content store + site registry + token registry + capped
interaction rewards + interaction rollup + identity document + service registry.

    node = GenesisNode()
    node.bootstrap()
    site = node.register_site("Acme", domain="acme.test")
    node.publish_page(site.site_id, "/", "Home", "<h1>Hi</h1>")
    node.anchor_nostr(events)
    node.submit_receipts(receipts); node.anchor_interactions()
    node.save("state.json"); node2 = GenesisNode.load("state.json")

Persistence writes a single JSON snapshot atomically (tmp + rename) and restores
all state after restart: ledger, content, sites/revisions, tokens/balances,
rewards, rollup (pending receipts, nonces, anchored locks, batches), identity and
services. Prototype: no live financial issuance; GEN here is a test asset.
"""
from __future__ import annotations

import base64
import json
import os
from typing import Any, Dict, List, Optional, Sequence

from . import identity as idn
from . import nostr as nostr_mod
from . import tx as txm
from .amount import Amount
from .channels import InteractionRollup, Receipt, sign_receipt
from .crypto import hash_obj, new_seed, public_key
from .economy import InteractionRewards, NATIVE_ID, TokenConfig, TokenRegistry
from .graph import BlockNode, Coordinate, Ledger
from .services import ServiceDescriptor, ServiceRegistry, make_service, publish_service
from .sites import PageRevision, Site, SiteRegistry
from .storage import ContentStore
from .tx import TxError

STATE_VERSION = 1
DEFAULT_CAP = "1000"


class NodeError(RuntimeError):
    pass


class GenesisNode:
    def __init__(self, secret: Optional[bytes] = None) -> None:
        self.secret: bytes = secret or new_seed()
        self.ledger = Ledger()
        self.store = ContentStore()
        self.sites = SiteRegistry(ledger=self.ledger, store=self.store)
        self.tokens = TokenRegistry()
        self.rewards = InteractionRewards(Amount.parse(DEFAULT_CAP))
        self.rollup = InteractionRollup(rewards=self.rewards)
        self.services = ServiceRegistry()
        self.identity = idn.create_identity(self.secret)
        self.boot_node_id: Optional[str] = None
        # WP-1b: transaction pool + account state (test assets only)
        self.accounts = txm.AccountState(network=txm.DEFAULT_NETWORK, operator=public_key(self.secret).hex())
        self.tx_pool: List[txm.Transaction] = []
        self._tx_seen: set = set()
        self.tx_history: List[str] = []
        self.tx_batches: List[Dict[str, Any]] = []
        self.max_tx_pool = 1000

    # ---- convenience ----------------------------------------------------
    @property
    def operator(self) -> str:
        return public_key(self.secret).hex()

    def bootstrap(self, payload: Optional[Dict[str, Any]] = None, timestamp: int = 0) -> BlockNode:
        if self.boot_node_id is not None:
            raise NodeError("node already bootstrapped")
        node = BlockNode.create(Coordinate(0, "genesis", "root"), kind="genesis", timestamp=timestamp,
                                payload=payload or {"protocol": "genesis-3d", "state_version": STATE_VERSION},
                                secret=self.secret)
        self.ledger.add(node)
        self.boot_node_id = node.id
        return node

    def register_site(self, name: str, domain: str = "", manifest: Optional[Dict[str, Any]] = None,
                      timestamp: int = 0, secret: Optional[bytes] = None) -> Site:
        return self.sites.register_site(name, secret or self.secret, domain=domain,
                                        timestamp=timestamp, manifest=manifest or {})

    def publish_page(self, site_id: str, route: str, title: str, content: bytes | str, *,
                     timestamp: int = 0, secret: Optional[bytes] = None,
                     permissions: Optional[Dict[str, Any]] = None) -> PageRevision:
        return self.sites.set_page(site_id, route, title, content, secret or self.secret,
                                   timestamp=timestamp, permissions=permissions)

    def anchor_nostr(self, events: Sequence[Dict[str, Any]], *, relays: Sequence[str] = (),
                     timestamp: int = 0, relation: str = "relay:local", namespace: str = "nostr") -> BlockNode:
        return nostr_mod.anchor_events(self.ledger, events, secret=self.secret,
                                       coordinate=Coordinate(self.ledger.next_x(), namespace, relation),
                                       relays=relays, timestamp=timestamp)

    def submit_receipts(self, receipts: Sequence[Receipt], trust_bps: int = 10_000) -> int:
        return self.rollup.submit_many(receipts, trust_bps)

    def anchor_interactions(self, timestamp: int = 0) -> BlockNode:
        return self.rollup.anchor(self.ledger, self.secret, timestamp=timestamp)

    def publish_service(self, name: str, version: str, capabilities: Sequence[str],
                        endpoints: Dict[str, str], contracts: Sequence[Dict[str, str]] = (),
                        timestamp: int = 0, secret: Optional[bytes] = None) -> ServiceDescriptor:
        secret = secret or self.secret
        d = make_service(secret, name, version, capabilities, endpoints, contracts, timestamp)
        node = publish_service(self.ledger, secret, d, timestamp=timestamp)
        self.services.register(d, node.id)
        return d

    def mint_test_tokens(self, to: Optional[str] = None, amount: str = "1000", timestamp: int = 0) -> Amount:
        """Mint GEN on this prototype node (TEST ASSET ONLY — no monetary value).

        Also records the issuance as a signed protocol `mint` transaction applied to
        the account state, so supply is traceable and conserved in `accounts`.
        """
        amt = Amount.parse(amount)
        recipient = to or self.operator
        self.tokens.mint(NATIVE_ID, recipient, amt, "network")
        mint_tx = txm.sign_transaction(self.secret, "mint", recipient, amt,
                                       nonce=self.accounts.nonce(self.operator) + 1,
                                       network=self.accounts.network, timestamp=timestamp,
                                       data={"purpose": "test-asset emission"})
        self.accounts.apply(mint_tx)
        self._tx_seen.add(mint_tx.id)
        self.tx_history.append(mint_tx.id)
        return amt

    # ---- WP-1b transaction pool -----------------------------------------
    def submit_tx(self, t: txm.Transaction) -> bool:
        """Validate and queue a signed transaction (network-bound, nonce-checked at anchor)."""
        if not t.verify(self.accounts.network):
            return False
        if t.id in self._tx_seen or any(p.id == t.id for p in self.tx_pool):
            return False
        if len(self.tx_pool) >= self.max_tx_pool:
            raise NodeError("transaction pool full")
        self.tx_pool.append(t)
        return True

    def anchor_txs(self, timestamp: int = 0) -> BlockNode:
        """Apply the pool atomically per transaction and anchor one `tx-batch` node.

        Invalid transactions are skipped and counted (they never mutate state).
        The node carries `tx_root` (Merkle root over applied tx ids) and
        `state_root` (Merkle root over the account state after the batch).
        """
        if not self.tx_pool:
            raise NodeError("no pending transactions")
        applied: List[txm.Transaction] = []
        rejected = 0
        for t in self.tx_pool:
            try:
                self.accounts.apply(t)
                applied.append(t)
                self._tx_seen.add(t.id)
                self.tx_history.append(t.id)
            except TxError:
                rejected += 1
                self._tx_seen.add(t.id)     # do not accept the same invalid tx again
        tx_root = txm.merkle.merkle_root([bytes.fromhex(t.id) for t in applied])
        state_root = self.accounts.state_root()
        node = BlockNode.create(
            Coordinate(self.ledger.next_x(), "txs", "batch"), kind="tx-batch",
            content_root=tx_root, tx_root=tx_root, state_root=state_root, timestamp=timestamp,
            payload={"count": len(applied), "rejected": rejected,
                     "tx_ids": [t.id for t in applied][:64], "network": self.accounts.network},
            secret=self.secret)
        self.ledger.add(node)
        self.tx_batches.append({"node_id": node.id, "applied": len(applied), "rejected": rejected,
                                "tx_root": tx_root, "state_root": state_root})
        self.tx_pool = []
        return node

    # ---- views ----------------------------------------------------------
    def status(self) -> Dict[str, Any]:
        return {
            "operator": self.operator,
            "did": self.identity.did,
            "bootstrapped": self.boot_node_id is not None,
            "nodes": len(self.ledger.nodes),
            "tips": len(self.ledger.tips()),
            "namespaces": sorted(self.ledger.by_namespace.keys()),
            "sites": len(self.sites.sites),
            "pages": sum(len(v) for v in self.sites.current.values()),
            "revisions": len(self.sites.revisions),
            "tokens": len(self.tokens.tokens),
            "balances": len(self.tokens.balances),
            "pending_receipts": len(self.rollup.pending),
            "anchored_batches": len(self.rollup.batches),
            "services": len(self.services.by_id),
            "content_blobs": len(self.store._blobs),
            "accounts": len(self.accounts.accounts),
            "tx_pool": len(self.tx_pool),
            "tx_batches": len(self.tx_batches),
            "state_root": self.accounts.state_root(),
            "integrity": self.ledger.verify_integrity(),
            "test_assets_only": True,
        }

    def explorer_snapshot(self) -> Dict[str, Any]:
        """Full JSON snapshot for the control panel (app/index.html) and 3D explorer."""
        graph = self.ledger.to_explorer_json(limit=500)
        nodes = []
        for n in self.ledger.nodes.values():
            nodes.append({
                "id": n.id, "x": n.coordinate.x, "y": n.coordinate.y, "z": n.coordinate.z,
                "kind": n.kind, "content_root": n.content_root, "timestamp": n.timestamp,
                "proposer": n.proposer[:16] + "…", "payload": n.payload,
                "parents": [p[:12] for p in n.parents],
            })
        sites = []
        for s in self.sites.sites.values():
            pages = [{"route": p.route, "title": p.title, "revision": p.revision,
                      "content_cid": p.content_cid[:16] + "…", "current": p.rev_id[:12]}
                     for p in self.sites.pages(s.site_id)]
            sites.append({"site_id": s.site_id, "name": s.name, "owner": s.owner[:16] + "…",
                          "domain": s.domain, "manifest": s.manifest, "pages": pages})
        tokens = []
        for t in self.tokens.tokens.values():
            tokens.append({"token_id": t.token_id, "name": t.name, "symbol": t.symbol,
                           "owner": t.owner[:16] if len(t.owner) > 16 else t.owner,
                           "supply": self.tokens.total_supply(t.token_id).format(),
                           "native": bool(t.metadata.get("native"))})
        return {
            "generated": "snapshot",
            "status": self.status(),
            "graph": graph,
            "nodes": nodes,
            "sites": sites,
            "tokens": tokens,
            "identity": self.identity.to_dict(),
            "services": [d.to_dict() for d in self.services.services()],
            "batches": self.rollup.batches,
            "storage": {"blobs": len(self.store._blobs), "pinned": len(self.store.pinned)},
        }

    # ---- persistence ------------------------------------------------------
    def to_state(self) -> Dict[str, Any]:
        return {
            "version": STATE_VERSION,
            "secret": self.secret.hex(),          # prototype local wallet file (never commit this file)
            "boot_node_id": self.boot_node_id,
            "ledger": [n.archive() for n in self.ledger.nodes.values()],
            "store": {cid: base64.b64encode(b).decode() for cid, b in self.store._blobs.items()},
            "pinned": sorted(self.store.pinned),
            "sites": {
                "sites": [s.__dict__ for s in self.sites.sites.values()],
                "domains": self.sites.domains,
                "revisions": [r.__dict__ for r in self.sites.revisions.values()],
                "current": {f"{k[0]}|{k[1]}": v for k, v in self.sites.current.items()},
                "history": {f"{k[0]}|{k[1]}": v for k, v in self.sites.history.items()},
                "anchors": self.sites.anchors,
            },
            "tokens": {
                "configs": [dict(t.__dict__) for t in self.tokens.tokens.values()],
                "balances": {f"{t}|{a}": v.atomic for (t, a), v in self.tokens.balances.items()},
                "allowances": {f"{t}|{o}|{s}": v.atomic for (t, o, s), v in self.tokens.allowances.items()},
            },
            "rewards": {
                "emission_cap": self.rewards.emission_cap.atomic,
                "actor_cap": self.rewards.actor_cap.atomic,
                "epoch": self.rewards.epoch,
                "distributed": {str(k): v for k, v in self.rewards.distributed.items()},
                "by_actor": {f"{e}|{a}": v for (e, a), v in self.rewards.by_actor.items()},
                "ledger": [[e, a, k, amt.atomic] for e, a, k, amt in self.rewards.ledger],
            },
            "rollup": self.rollup.to_dict(),
            "identity": self.identity.to_dict(),
            "services": [d.to_dict() for d in self.services.by_id.values()],
            "accounts": self.accounts.to_dict(),
            "tx_pool": [t.to_dict() for t in self.tx_pool],
            "tx_seen": sorted(self._tx_seen),
            "tx_history": self.tx_history,
            "tx_batches": self.tx_batches,
        }

    @classmethod
    def from_state(cls, st: Dict[str, Any]) -> "GenesisNode":
        if int(st.get("version", 0)) != STATE_VERSION:
            raise NodeError("unsupported state version")
        node = cls(secret=bytes.fromhex(st["secret"]))
        node.boot_node_id = st.get("boot_node_id")
        for nd in st.get("ledger", []):
            node.ledger.add(BlockNode.from_archive(nd))
        for cid, b64 in st.get("store", {}).items():
            node.store._blobs[cid] = base64.b64decode(b64)
        node.store.pinned = set(st.get("pinned", []))

        s = st.get("sites", {})
        for sd in s.get("sites", []):
            site = Site(**{**sd, "administrators": tuple(sd.get("administrators", ())),
                           "domain_aliases": tuple(sd.get("domain_aliases", ()))})
            node.sites.sites[site.site_id] = site
        node.sites.domains = dict(s.get("domains", {}))
        for rd in s.get("revisions", []):
            rev = PageRevision(**rd)
            node.sites.revisions[rev.rev_id] = rev
        for k, v in s.get("current", {}).items():
            sid, route = k.split("|", 1)
            node.sites.current[(sid, route)] = v
        for k, v in s.get("history", {}).items():
            sid, route = k.split("|", 1)
            node.sites.history[(sid, route)] = list(v)
        node.sites.anchors = dict(s.get("anchors", {}))
        # note: for intervals of 1, str.split(sep, 1) returns after the first separator;
        # routes always start with "/", site ids never contain "|".

        t = st.get("tokens", {})
        node.tokens.tokens.clear()
        for td in t.get("configs", []):
            cfg = TokenConfig(**td)
            node.tokens.tokens[cfg.token_id] = cfg
        node.tokens.balances = {}
        for k, v in t.get("balances", {}).items():
            tid, acct = k.split("|", 1)
            node.tokens.balances[(tid, acct)] = Amount(int(v))
        node.tokens.allowances = {}
        for k, v in t.get("allowances", {}).items():
            tid, owner, spender = k.split("|", 2)
            node.tokens.allowances[(tid, owner, spender)] = Amount(int(v))

        r = st.get("rewards", {})
        rw = InteractionRewards(Amount(int(r["emission_cap"])), actor_cap=Amount(int(r["actor_cap"])),
                                epoch=int(r.get("epoch", 0)))
        rw.distributed = {int(k): int(v) for k, v in r.get("distributed", {}).items()}
        rw.by_actor = {}
        for k, v in r.get("by_actor", {}).items():
            e, a = k.split("|", 1)
            rw.by_actor[(int(e), a)] = int(v)
        rw.ledger = [(int(e), a, k, Amount(int(amt))) for e, a, k, amt in r.get("ledger", [])]
        node.rewards = rw
        node.rollup = InteractionRollup.from_dict(st.get("rollup", {}), rewards=rw)

        node.identity = idn.IdentityDocument(
            did=st["identity"]["did"], ed25519=st["identity"]["ed25519"],
            nostr_pubkey=st["identity"].get("nostr_pubkey"),
            services=tuple(st["identity"].get("services", ())),
            created_at=int(st["identity"].get("created_at", 0)),
            updated_at=int(st["identity"].get("updated_at", 0)),
            sequence=int(st["identity"].get("sequence", 1)),
            previous=st["identity"].get("previous", ""),
            controller=st["identity"].get("controller", ""),
            signature=st["identity"].get("signature", ""),
            rotation_signature=st["identity"].get("rotation_signature", ""),
        )
        node.services = ServiceRegistry()
        for sd in st.get("services", []):
            node.services.register(ServiceDescriptor.from_dict(sd))
        if "accounts" in st:
            node.accounts = txm.AccountState.from_dict(st["accounts"])
        node.tx_pool = [txm.Transaction.from_dict(d) for d in st.get("tx_pool", [])]
        node._tx_seen = set(st.get("tx_seen", []))
        node.tx_history = list(st.get("tx_history", []))
        node.tx_batches = list(st.get("tx_batches", []))
        return node

    def save(self, path: str) -> None:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.to_state(), f, separators=(",", ":"), sort_keys=True)
        os.replace(tmp, path)

    @classmethod
    def load(cls, path: str) -> "GenesisNode":
        with open(path, "r", encoding="utf-8") as f:
            return cls.from_state(json.load(f))

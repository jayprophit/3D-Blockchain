"""WP-5: persistent SQLite indexer (off-consensus, rebuildable).

Indexes: ledger nodes, typed edges, transactions, manifests, services.
The index is a **projection**, never authoritative: `consistency(ledger)` compares
the indexed node id set against the ledger, and `rebuild(ledger)` recreates the
index deterministically. Supports search, filtering, pagination and reopen.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from typing import Any, Dict, Iterable, List, Optional

from .edges import EdgeRegistry
from .graph import Ledger
from .recursive import Manifest
from .tx import Transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS nodes (id TEXT PRIMARY KEY, x INTEGER, y TEXT, z TEXT, kind TEXT,
  proposer TEXT, timestamp INTEGER, content_root TEXT, payload TEXT);
CREATE INDEX IF NOT EXISTS ix_nodes_y ON nodes(y);
CREATE INDEX IF NOT EXISTS ix_nodes_kind ON nodes(kind);
CREATE TABLE IF NOT EXISTS edges (id TEXT PRIMARY KEY, source TEXT, target TEXT, pipeline TEXT,
  label TEXT, version INTEGER, status TEXT, author TEXT, created_at INTEGER);
CREATE INDEX IF NOT EXISTS ix_edges_pipeline ON edges(pipeline);
CREATE TABLE IF NOT EXISTS txs (id TEXT PRIMARY KEY, network TEXT, kind TEXT, sender TEXT, recipient TEXT,
  amount INTEGER, fee INTEGER, nonce INTEGER, timestamp INTEGER);
CREATE INDEX IF NOT EXISTS ix_txs_sender ON txs(sender);
CREATE TABLE IF NOT EXISTS manifests (id TEXT PRIMARY KEY, name TEXT, owner TEXT, version INTEGER,
  parent TEXT, created_at INTEGER);
CREATE TABLE IF NOT EXISTS services (id TEXT PRIMARY KEY, name TEXT, version TEXT, provider TEXT, capabilities TEXT);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""


class Indexer:
    def __init__(self, path: str = ":memory:") -> None:
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ---- indexing -----------------------------------------------------
    def index_node(self, node: Any) -> bool:
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO nodes VALUES (?,?,?,?,?,?,?,?,?)",
            (node.id, node.coordinate.x, node.coordinate.y, node.coordinate.z, node.kind, node.proposer,
             node.timestamp, node.content_root, json.dumps(node.payload, sort_keys=True)))
        self.conn.commit()
        return cur.rowcount > 0

    def index_ledger(self, ledger: Ledger) -> int:
        return sum(1 for n in ledger.nodes.values() if self.index_node(n))

    def index_edges(self, registry: EdgeRegistry) -> int:
        n = 0
        for e in registry.records.values():
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO edges VALUES (?,?,?,?,?,?,?,?,?)",
                (e.id, e.source, e.target, e.pipeline, e.label, e.version, e.status, e.author, e.created_at))
            n += 1 if cur.rowcount > 0 else 0
        self.conn.commit()
        return n

    def index_txs(self, txs: Iterable[Transaction]) -> int:
        n = 0
        for t in txs:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO txs VALUES (?,?,?,?,?,?,?,?,?)",
                (t.id, t.network, t.kind, t.sender, t.recipient, t.amount, t.fee, t.nonce, t.timestamp))
            n += 1 if cur.rowcount > 0 else 0
        self.conn.commit()
        return n

    def index_manifests(self, manifests: Iterable[Manifest]) -> int:
        n = 0
        for m in manifests:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO manifests VALUES (?,?,?,?,?,?)",
                (m.id, m.name, m.owner, m.version, m.parent, m.created_at))
            n += 1 if cur.rowcount > 0 else 0
        self.conn.commit()
        return n

    def index_services(self, descriptors: Iterable[Any]) -> int:
        n = 0
        for d in descriptors:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO services VALUES (?,?,?,?,?)",
                (d.id, d.name, d.version, d.provider, json.dumps(sorted(d.capabilities))))
            n += 1 if cur.rowcount > 0 else 0
        self.conn.commit()
        return n

    # ---- queries ------------------------------------------------------
    def search(self, q: str = "", kind: Optional[str] = None, namespace: Optional[str] = None,
               limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
        with self._lock:
            return self._search(q, kind, namespace, limit, offset)

    def _search(self, q: str = "", kind: Optional[str] = None, namespace: Optional[str] = None,
                limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
        sql = "SELECT id,x,y,z,kind,proposer,timestamp,content_root,payload FROM nodes WHERE 1=1"
        args: List[Any] = []
        if q:
            sql += " AND (id LIKE ? OR y LIKE ? OR z LIKE ? OR kind LIKE ? OR payload LIKE ?)"
            args += [f"%{q}%"] * 5
        if kind:
            sql += " AND kind = ?"
            args.append(kind)
        if namespace:
            sql += " AND y = ?"
            args.append(namespace)
        sql += " ORDER BY x, id LIMIT ? OFFSET ?"
        args += [int(limit), int(offset)]
        cols = ["id", "x", "y", "z", "kind", "proposer", "timestamp", "content_root", "payload"]
        return [dict(zip(cols, row)) for row in self.conn.execute(sql, args)]

    def get_node(self, node_id: str) -> Optional[Dict[str, Any]]:
        rows = self.search(limit=1, offset=0, q="") if False else None
        row = self.conn.execute(
            "SELECT id,x,y,z,kind,proposer,timestamp,content_root,payload FROM nodes WHERE id=?", (node_id,)).fetchone()
        if not row:
            return None
        cols = ["id", "x", "y", "z", "kind", "proposer", "timestamp", "content_root", "payload"]
        return dict(zip(cols, row))

    def count(self, table: str) -> int:
        if table not in ("nodes", "edges", "txs", "manifests", "services"):
            raise ValueError("unknown table")
        return int(self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])

    def txs_by_account(self, addr: str) -> List[Dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT id,kind,sender,recipient,amount,fee,nonce,timestamp FROM txs WHERE sender=? OR recipient=? ORDER BY nonce",
            (addr, addr)).fetchall()
        cols = ["id", "kind", "sender", "recipient", "amount", "fee", "nonce", "timestamp"]
        return [dict(zip(cols, r)) for r in rows]

    # ---- consistency / rebuild ----------------------------------------
    def consistency(self, ledger: Ledger) -> bool:
        indexed = {r[0] for r in self.conn.execute("SELECT id FROM nodes")}
        return indexed == set(ledger.nodes.keys())

    def rebuild(self, ledger: Ledger, edges: Optional[EdgeRegistry] = None,
                txs: Optional[Iterable[Transaction]] = None, manifests: Optional[Iterable[Manifest]] = None,
                services: Optional[Iterable[Any]] = None) -> int:
        for t in ("nodes", "edges", "txs", "manifests", "services"):
            self.conn.execute(f"DELETE FROM {t}")
        self.conn.commit()
        n = self.index_ledger(ledger)
        if edges is not None:
            self.index_edges(edges)
        if txs is not None:
            self.index_txs(txs)
        if manifests is not None:
            self.index_manifests(manifests)
        if services is not None:
            self.index_services(services)
        return n

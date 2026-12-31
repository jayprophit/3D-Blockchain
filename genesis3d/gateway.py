"""WP-6: authenticated HTTP gateway (versioned JSON API, v1).

Design:
* read endpoints are unauthenticated (public ledger views);
* write endpoints require `Authorization: Bearer <capability token id>` where the
  token is a `identity.CapabilityToken` registered with the gateway and must
  contain the required capability string (e.g. "gateway:write:tx", "gateway:anchor");
* per-token sliding-window rate limit (default 60 requests / 60 s);
* body size limit (64 KB); every request is recorded in the audit log;
* `Gateway.handle()` is a pure function (no sockets) so it can be unit-tested;
  `GatewayServer` wraps it in `http.server.ThreadingHTTPServer` on 127.0.0.1.

This is a local/controlled-network prototype: plain HTTP, no TLS termination,
single process. Do not expose it to untrusted networks.
"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from .channels import Receipt, TrustVerdict
from .crypto import hash_obj
from .identity import CapabilityToken
from .tx import Transaction, TxError

MAX_BODY = 64 * 1024
CAP_TX = "gateway:write:tx"
CAP_RECEIPTS = "gateway:write:receipts"
CAP_ANCHOR = "gateway:anchor"
CAP_ADMIN = "gateway:admin"


class Gateway:
    def __init__(self, node: Any, indexer: Any = None, *, clock: Any = None,
                 rate_limit: int = 60, rate_window: float = 60.0, audit_limit: int = 1000,
                 vset: Any = None, p2p_service: Any = None) -> None:
        self.node = node
        self.indexer = indexer
        self.vset = vset
        self.p2p_service = p2p_service
        self.clock = clock or time.time
        self.tokens: Dict[str, CapabilityToken] = {}
        self.rate_limit = rate_limit
        self.rate_window = rate_window
        self.audit: List[Dict[str, Any]] = []
        self.audit_limit = audit_limit
        self._hits: Dict[str, List[float]] = {}

    # ---- tokens -------------------------------------------------------
    def add_token(self, token: CapabilityToken) -> None:
        if not token.verify():
            raise ValueError("invalid capability token")
        self.tokens[token.id] = token

    def revoke_token(self, token_id: str) -> bool:
        """Revoke a capability token (takes effect immediately)."""
        return self.tokens.pop(token_id, None) is not None

    def _authorise(self, headers: Dict[str, str], capability: str, now: float) -> Tuple[Optional[str], int]:
        auth = headers.get("authorization") or headers.get("Authorization") or ""
        if not auth.startswith("Bearer "):
            return None, 401
        tid = auth[7:].strip()
        token = self.tokens.get(tid)
        if token is None or not token.verify(at_time=int(now)):
            return None, 401
        if capability not in token.capabilities:
            return None, 403
        # sliding-window rate limit per token
        window = [t for t in self._hits.get(tid, []) if now - t < self.rate_window]
        if len(window) >= self.rate_limit:
            self._hits[tid] = window
            return None, 429
        window.append(now)
        self._hits[tid] = window
        return tid, 200

    # ---- dispatch -----------------------------------------------------
    def handle(self, method: str, path: str, query: Optional[Dict[str, List[str]]] = None,
               body: Optional[bytes] = None, headers: Optional[Dict[str, str]] = None) -> Tuple[int, Dict[str, Any]]:
        now = float(self.clock())
        headers = headers or {}
        query = query or {}
        actor = "anonymous"
        try:
            status, payload = self._route(method.upper(), path, query, body or b"", headers, now, self._actor)
            actor = getattr(self, "_actor", "anonymous")
        except _HttpError as e:
            status, payload = e.status, {"error": e.message}
        except Exception as e:  # noqa: BLE001
            status, payload = 500, {"error": f"internal error: {type(e).__name__}"}
        prev = self.audit[-1]["hash"] if self.audit else "0" * 64
        entry = {"ts": int(now), "method": method.upper(), "path": path, "status": status, "actor": actor, "prev": prev}
        entry["hash"] = hash_obj(entry)          # tamper-evident hash chain over the audit log
        self.audit.append(entry)
        if len(self.audit) > self.audit_limit:
            self.audit = self.audit[-self.audit_limit:]
        return status, payload

    def verify_audit(self) -> Tuple[bool, str]:
        """Recompute the audit hash chain; returns (ok, problem)."""
        prev = "0" * 64
        for i, e in enumerate(self.audit):
            if e.get("prev") != prev:
                return False, f"entry {i}: broken prev link"
            body = {k: e[k] for k in ("ts", "method", "path", "status", "actor", "prev")}
            if hash_obj(body) != e.get("hash"):
                return False, f"entry {i}: hash mismatch (entry altered)"
            prev = e["hash"]
        return True, "ok"

    _actor = "anonymous"

    def _route(self, method: str, path: str, query: Dict[str, List[str]], body: bytes,
               headers: Dict[str, str], now: float, _actor: Any) -> Tuple[int, Dict[str, Any]]:
        self._actor = "anonymous"
        parts = [p for p in path.split("/") if p]
        if len(parts) < 2 or parts[0] != "v1":
            raise _HttpError(404, "unknown path (expected /v1/...)")
        resource = parts[1]

        def q1(name: str, default: Optional[str] = None) -> Optional[str]:
            v = query.get(name)
            return v[0] if v else default

        if method == "GET":
            if resource == "status":
                st = dict(self.node.status())
                if self.indexer is not None:
                    st["indexer_consistent"] = self.indexer.consistency(self.node.ledger)
                return 200, st
            if resource == "state-root":
                return 200, {"state_root": self.node.accounts.state_root(), "network": self.node.accounts.network}
            if resource == "blocks":
                if len(parts) == 3:
                    n = self.node.ledger.nodes.get(parts[2])
                    if n is None:
                        raise _HttpError(404, "block not found")
                    return 200, {"block": n.archive()}
                return 200, {"blocks": self._blocks(q1("q", ""), q1("kind"), q1("namespace"),
                                                   int(q1("limit", "50")), int(q1("offset", "0")))}
            if resource == "accounts" and len(parts) == 3:
                addr = parts[2]
                return 200, {"account": addr, "balance": self.node.accounts.balance(addr).format(),
                             "balance_atomic": self.node.accounts.balance(addr).atomic,
                             "nonce": self.node.accounts.nonce(addr),
                             "proof": self._proof(addr)}
            if resource == "transactions" and len(parts) == 3:
                tx = self._find_tx(parts[2])
                if tx is None:
                    raise _HttpError(404, "transaction not found")
                return 200, {"transaction": tx}
            if resource == "tx-batches":
                return 200, {"batches": self.node.tx_batches}
            if resource == "sites":
                return 200, {"sites": [{"site_id": s.site_id, "name": s.name, "domain": s.domain,
                                        "owner": s.owner, "manifest": s.manifest}
                                       for s in self.node.sites.sites.values()]}
            if resource == "sites" and len(parts) >= 5 and parts[3] == "pages":
                site_id = parts[2]
                route = "/" + "/".join(parts[4:])
                rev = self.node.sites.page(site_id, route)
                if rev is None:
                    raise _HttpError(404, "page not found")
                return 200, {"page": {"site_id": site_id, "route": route, "title": rev.title,
                                      "revision": rev.revision, "content_cid": rev.content_cid,
                                      "rev_id": rev.rev_id}}
            if resource == "services":
                return 200, {"services": [d.to_dict() for d in self.node.services.services()]}
            if resource == "identity":
                return 200, {"did": self.node.identity.to_dict()}
            if resource == "validators":
                if self.vset is None:
                    raise _HttpError(503, "no validator set attached")
                return 200, {"members": [{"validator": k, "power": v} for k, v in sorted(self.vset.members.items())],
                             "quorum_bps": self.vset.quorum_bps, "quorum_power": self.vset.quorum_power,
                             "total_power": self.vset.total_power}
            if resource == "peers":
                if self.p2p_service is None:
                    raise _HttpError(503, "peer service not attached")
                return 200, {"peers": [{"pubkey": k, **v} for k, v in self.p2p_service.peers.items()]}
            if resource == "audit":
                tid, code = self._authorise(headers, CAP_ADMIN, now)
                if code != 200:
                    raise _HttpError(code, "unauthorised")
                self._actor = tid or "?"
                return 200, {"audit": self.audit[-int(q1("limit", "100")):]}
            if resource == "search":
                if self.indexer is None:
                    raise _HttpError(503, "indexer not attached")
                return 200, {"results": self.indexer.search(q=q1("q", ""), kind=q1("kind"),
                                                             namespace=q1("namespace"),
                                                             limit=int(q1("limit", "50")), offset=int(q1("offset", "0")))}
            raise _HttpError(404, "unknown resource")

        if method == "POST":
            if len(body) > MAX_BODY:
                raise _HttpError(413, "body too large")
            try:
                data = json.loads(body.decode("utf-8") or "{}")
            except (ValueError, UnicodeDecodeError):
                raise _HttpError(400, "invalid JSON body")
            if not isinstance(data, dict):
                raise _HttpError(400, "JSON body must be an object")

            if resource == "transactions" and len(parts) == 3 and parts[2] == "anchor":
                tid, code = self._authorise(headers, CAP_ANCHOR, now)
                if code != 200:
                    raise _HttpError(code, "unauthorised")
                self._actor = tid or "?"
                try:
                    node = self.node.anchor_txs(timestamp=int(data.get("timestamp", 0)))
                except Exception as e:  # noqa: BLE001
                    raise _HttpError(409, f"cannot anchor: {e}")
                return 200, {"node_id": node.id, "tx_root": node.tx_root, "state_root": node.state_root,
                             "count": node.payload["count"], "rejected": node.payload["rejected"]}
            if resource == "index" and len(parts) == 3 and parts[2] == "rebuild":
                tid, code = self._authorise(headers, CAP_ADMIN, now)
                if code != 200:
                    raise _HttpError(code, "unauthorised")
                self._actor = tid or "?"
                if self.indexer is None:
                    raise _HttpError(503, "indexer not attached")
                n = self.indexer.rebuild(self.node.ledger)
                return 200, {"rebuilt": n, "consistent": self.indexer.consistency(self.node.ledger)}
            if resource == "receipts" and len(parts) == 3 and parts[2] == "anchor":
                tid, code = self._authorise(headers, CAP_ANCHOR, now)
                if code != 200:
                    raise _HttpError(code, "unauthorised")
                self._actor = tid or "?"
                try:
                    node = self.node.anchor_interactions(timestamp=int(data.get("timestamp", 0)))
                except Exception as e:  # noqa: BLE001
                    raise _HttpError(409, f"cannot anchor: {e}")
                return 200, {"node_id": node.id, "batch_root": node.content_root, "count": node.payload["count"]}
            if resource == "transactions":
                tid, code = self._authorise(headers, CAP_TX, now)
                if code != 200:
                    raise _HttpError(code, "unauthorised")
                self._actor = tid or "?"
                try:
                    t = Transaction.from_dict(data.get("tx", data))
                except (KeyError, TypeError, ValueError):
                    raise _HttpError(400, "malformed transaction envelope")
                if not self.node.submit_tx(t):
                    raise _HttpError(409, "transaction rejected (invalid signature/network or duplicate)")
                return 202, {"accepted": True, "tx_id": t.id}
            if resource == "receipts":
                tid, code = self._authorise(headers, CAP_RECEIPTS, now)
                if code != 200:
                    raise _HttpError(code, "unauthorised")
                self._actor = tid or "?"
                try:
                    r = Receipt.from_dict(data["receipt"])
                    vd = data.get("verdict")
                    verdict = None
                    if vd:
                        verdict = TrustVerdict(validator=str(vd["validator"]), receipt_id=str(vd["receipt_id"]),
                                               trust_bps=int(vd["trust_bps"]), policy_id=str(vd.get("policy_id", "default")),
                                               timestamp=int(vd.get("timestamp", 0)), signature=str(vd.get("signature", "")))
                except (KeyError, TypeError, ValueError):
                    raise _HttpError(400, "malformed receipt or verdict")
                ok = self.node.rollup.submit(r, verdict=verdict) if verdict is not None else self.node.rollup.submit(r)
                if not ok:
                    raise _HttpError(409, "receipt rejected")
                return 202, {"accepted": True, "receipt_id": r.id}
            raise _HttpError(404, "unknown resource")
        raise _HttpError(405, "method not allowed")

    # ---- helpers ------------------------------------------------------
    def _blocks(self, q: str, kind: Optional[str], namespace: Optional[str], limit: int, offset: int) -> List[Dict[str, Any]]:
        limit = max(1, min(500, limit))
        if self.indexer is not None:
            return self.indexer.search(q=q, kind=kind, namespace=namespace, limit=limit, offset=offset)
        nodes = list(self.node.ledger.nodes.values())
        if kind:
            nodes = [n for n in nodes if n.kind == kind]
        if namespace:
            nodes = [n for n in nodes if n.coordinate.y == namespace]
        if q:
            ql = q.lower()
            nodes = [n for n in nodes if ql in (n.id + n.coordinate.y + n.coordinate.z + n.kind).lower()]
        nodes.sort(key=lambda n: (n.coordinate.x, n.id))
        return [n.archive() for n in nodes[offset: offset + limit]]

    def _find_tx(self, tx_id: str) -> Optional[Dict[str, Any]]:
        if self.indexer is not None:
            rows = self.indexer.conn.execute(
                "SELECT id,network,kind,sender,recipient,amount,fee,nonce,timestamp FROM txs WHERE id=?", (tx_id,)).fetchone()
            if rows:
                return dict(zip(["id", "network", "kind", "sender", "recipient", "amount", "fee", "nonce", "timestamp"], rows))
        return None

    def _proof(self, addr: str) -> Optional[Dict[str, Any]]:
        try:
            proof, idx = self.node.accounts.account_proof(addr)
        except Exception:  # noqa: BLE001
            return None
        return {"proof": proof, "index": idx, "root": self.node.accounts.state_root(),
                "count": len(self.node.accounts.accounts)}


class _HttpError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class GatewayServer:
    """Threaded HTTP server wrapper for local/controlled-network use."""

    def __init__(self, gateway: Gateway, host: str = "127.0.0.1", port: int = 0,
                 allowed_origins: Optional[List[str]] = None) -> None:
        """allowed_origins: None = loopback origins only (default); ["*"] = any (development only);
        otherwise an explicit list of trusted origins."""
        gw = gateway
        policy = allowed_origins

        def origin_allowed(origin: str) -> bool:
            if not origin:
                return False
            if policy == ["*"] or policy == ["*", ] or (isinstance(policy, list) and "*" in policy):
                return True
            if policy is None:
                return origin.startswith("http://127.0.0.1") or origin.startswith("http://localhost")
            return origin in policy

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:  # silence
                return

            def _do(self, method: str) -> None:
                parsed = urlparse(self.path)
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length > 0 else b""
                status, payload = gw.handle(method, parsed.path, parse_qs(parsed.query), body, dict(self.headers))
                raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
                self.send_response(status)
                self._cors()
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_OPTIONS(self) -> None:  # noqa: N802
                origin = self.headers.get("Origin") or ""
                if origin_allowed(origin):
                    self.send_response(204)
                    self._cors()
                else:
                    self.send_response(403)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def _cors(self) -> None:
                origin = self.headers.get("Origin") or ""
                if not origin_allowed(origin):
                    return
                if policy is not None and "*" in policy:
                    self.send_header("Access-Control-Allow-Origin", "*")
                else:
                    self.send_header("Access-Control-Allow-Origin", origin)
                    self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

            def do_GET(self) -> None:      # noqa: N802
                self._do("GET")

            def do_POST(self) -> None:     # noqa: N802
                self._do("POST")

        self.httpd = ThreadingHTTPServer((host, port), Handler)
        self.port = self.httpd.server_address[1]
        self.host = host
        self._thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)

    def start(self) -> int:
        self._thread.start()
        return self.port

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self._thread.join(timeout=2.0)

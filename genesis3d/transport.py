"""WP-3b: real socket transport for the P2P layer (TCP, length-prefixed JSON frames).

* Frame = 4-byte big-endian length + UTF-8 JSON object; max frame 1 MiB.
* `SocketNetwork` is a transport with the same `register/send/cut/heal` surface as
  `p2p.InMemoryNetwork`, so `p2p.P2PService` runs unchanged on top of it.
* Each node listens on 127.0.0.1:<ephemeral port> (configurable) and dispatches
  received messages to its handler in a daemon thread.
* Messages are fire-and-forget datagrams over short-lived TCP connections; the
  authentication is the signed `PeerMessage` envelope itself (not the transport).
* Intended for controlled networks / localhost qualification. No TLS, no NAT
  traversal, no discovery protocol — a peer address directory is shared in-process
  or carried in `hello` payloads for real multi-device runs (planned).
"""
from __future__ import annotations

import json
import socket
import struct
import threading
from typing import Any, Callable, Dict, Optional, Tuple

from .p2p import PeerMessage, sign_message

MAX_FRAME = 1 << 20  # 1 MiB


class TransportError(ValueError):
    pass


def encode_frame(obj: Dict[str, Any]) -> bytes:
    data = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(data) > MAX_FRAME:
        raise TransportError("frame too large")
    return struct.pack(">I", len(data)) + data


def _recv_exact(conn: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = conn.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("connection closed")
        buf += chunk
    return buf


def read_frame(conn: socket.socket) -> Dict[str, Any]:
    (length,) = struct.unpack(">I", _recv_exact(conn, 4))
    if length == 0 or length > MAX_FRAME:
        raise TransportError("bad frame length")
    return json.loads(_recv_exact(conn, length).decode("utf-8"))


class SocketNetwork:
    """Directory-based TCP transport: node_id -> (host, port)."""

    def __init__(self, host: str = "127.0.0.1") -> None:
        self.host = host
        self.address: Dict[str, Tuple[str, int]] = {}
        self.handlers: Dict[str, Callable[[PeerMessage], None]] = {}
        self.cuts: set = set()
        self.bytes_total = 0
        self.messages_total = 0
        self.dropped = 0
        self._servers: Dict[str, socket.socket] = {}
        self._threads: Dict[str, threading.Thread] = {}
        self._stop = threading.Event()

    # ---- server side --------------------------------------------------
    def register(self, peer_id: str, handler: Callable[[PeerMessage], None]) -> None:
        self.handlers[peer_id] = handler
        if peer_id in self._servers:
            return
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, 0))
        srv.listen(16)
        srv.settimeout(0.25)
        self._servers[peer_id] = srv
        self.address[peer_id] = srv.getsockname()
        t = threading.Thread(target=self._accept_loop, args=(peer_id, srv), daemon=True)
        self._threads[peer_id] = t
        t.start()

    def _accept_loop(self, peer_id: str, srv: socket.socket) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            try:
                conn.settimeout(2.0)
                raw = read_frame(conn)
                msg = PeerMessage(type=str(raw.get("type", "")), sender=str(raw.get("sender", "")),
                                  payload=dict(raw.get("payload", {})), timestamp=int(raw.get("timestamp", 0)),
                                  signature=str(raw.get("signature", "")))
                handler = self.handlers.get(peer_id)
                if handler is not None:
                    handler(msg)
            except (OSError, ValueError, ConnectionError, TransportError, KeyError, TypeError):
                self.dropped += 1
            finally:
                try:
                    conn.close()
                except OSError:
                    pass

    # ---- client side --------------------------------------------------
    def cut(self, a: str, b: str) -> None:
        self.cuts.add(frozenset((a, b)))

    def heal(self, a: str, b: str) -> None:
        self.cuts.discard(frozenset((a, b)))

    def send(self, src: str, dst: str, msg: PeerMessage) -> bool:
        if src == dst or dst not in self.address or frozenset((src, dst)) in self.cuts:
            self.dropped += 1
            return False
        frame = encode_frame(msg.to_dict())
        try:
            with socket.create_connection(self.address[dst], timeout=2.0) as s:
                s.settimeout(2.0)
                s.sendall(frame)
        except OSError:
            self.dropped += 1
            return False
        self.bytes_total += len(frame)
        self.messages_total += 1
        return True

    def stop(self) -> None:
        self._stop.set()
        for srv in self._servers.values():
            try:
                srv.close()
            except OSError:
                pass
        for t in self._threads.values():
            t.join(timeout=1.0)


def wait_until(predicate: Callable[[], bool], timeout: float = 3.0, interval: float = 0.02) -> bool:
    """Tiny polling helper for asynchronous transport tests."""
    import time
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()

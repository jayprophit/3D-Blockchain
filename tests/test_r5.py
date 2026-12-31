"""R5 tests: WP-3b socket transport + vote gossip; WP-6 authenticated HTTP gateway (handler + server)."""
import json
import os
import sys
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from genesis3d import channels, identity, indexer, p2p, transport, voting
from genesis3d import gateway as gw
from genesis3d.amount import Amount
from genesis3d.crypto import new_keypair, public_key
from genesis3d.node import GenesisNode
from genesis3d.tx import sign_transaction


class TestSocketTransportAndVoteGossip(unittest.TestCase):
    def test_tcp_sync_partition_recovery_and_vote_certificate(self):
        net = transport.SocketNetwork("127.0.0.1")
        try:
            n1, n2, n3 = GenesisNode(), GenesisNode(), GenesisNode()
            s1 = p2p.P2PService("node-1", n1.ledger, n1.secret, net)
            s2 = p2p.P2PService("node-2", n2.ledger, n2.secret, net)
            s3 = p2p.P2PService("node-3", n3.ledger, n3.secret, net)
            n1.bootstrap(timestamp=1)
            site = n1.register_site("Acme", domain="acme.test", timestamp=2)
            n1.publish_page(site.site_id, "/", "Home", "<h1>Acme</h1>", timestamp=3)
            # pre-share the peer directory so hello messages do not bounce replies in this test
            s1.peers[n2.operator] = {"node_id": "node-2"}
            s1.peers[n3.operator] = {"node_id": "node-3"}
            s2.peers[n1.operator] = {"node_id": "node-1"}
            s3.peers[n1.operator] = {"node_id": "node-1"}
            self.assertEqual(s1.announce(), 2)
            self.assertTrue(transport.wait_until(lambda: n1.operator in s2.peers and n1.operator in s3.peers))
            # pull sync over TCP
            got = s2.sync_from(n1.operator)
            self.assertTrue(transport.wait_until(lambda: len(n2.ledger.nodes) == len(n1.ledger.nodes)))
            self.assertEqual(set(n2.ledger.nodes), set(n1.ledger.nodes))
            self.assertTrue(n2.ledger.verify_integrity())
            # partition node-3 from node-1 then heal
            net.cut("node-3", "node-1")
            s3.sync_from(n1.operator)
            self.assertFalse(transport.wait_until(lambda: len(n3.ledger.nodes) == len(n1.ledger.nodes), timeout=0.4))
            net.heal("node-3", "node-1")
            s3.sync_from(n1.operator)
            self.assertTrue(transport.wait_until(lambda: len(n3.ledger.nodes) == len(n1.ledger.nodes)))
            self.assertEqual(set(n3.ledger.nodes), set(n1.ledger.nodes))
            # ---- vote gossip: three validators sign a vote for node-1's boot block
            keys = [new_keypair()[0] for _ in range(3)]
            vset = voting.ValidatorSet({public_key(k).hex(): 1 for k in keys}, quorum_bps=6667)
            block = n1.boot_node_id
            v1, v2, v3 = (voting.sign_vote(k, block, height=1, view=0) for k in keys)
            s2.broadcast_vote(v1)
            s3.broadcast_vote(v2)
            s3.broadcast_vote(v3)
            self.assertTrue(transport.wait_until(lambda: len(s1.votes.get(block, [])) == 3))
            cert = s1.collect(vset, block, height=1, view=0)
            self.assertIsNotNone(cert)
            self.assertTrue(cert.verify(vset))
            self.assertEqual(cert.weight, 3)
            # a cut peer's vote does not arrive; after healing it does (new vote id via different view)
            net.cut("node-3", "node-1")
            n_before = len(s1.votes.get(block, []))
            v4 = voting.sign_vote(keys[0], block, height=1, view=1)
            s3.broadcast_vote(v4)
            self.assertFalse(transport.wait_until(lambda: len(s1.votes.get(block, [])) > n_before, timeout=0.4))
            net.heal("node-3", "node-1")
            s3.broadcast_vote(v4)
            self.assertTrue(transport.wait_until(lambda: len(s1.votes.get(block, [])) == n_before + 1))
            # transport accounting
            self.assertGreater(net.bytes_total, 0)
            self.assertGreater(net.messages_total, 0)
            # malformed frame on a raw socket is dropped without killing the server
            import socket, struct
            host, port = net.address["node-1"]
            with socket.create_connection((host, port), timeout=2) as c:
                c.sendall(struct.pack(">I", 50) + b"not json")
            self.assertTrue(transport.wait_until(lambda: net.dropped >= 1))
            # server still answers valid traffic
            s2.sync_from(n1.operator)
        finally:
            net.stop()

    def test_frame_codec_limits(self):
        f = transport.encode_frame({"a": 1})
        self.assertEqual(int.from_bytes(f[:4], "big"), len(f) - 4)
        with self.assertRaises(transport.TransportError):
            transport.encode_frame({"big": "x" * (transport.MAX_FRAME + 1)})


class TestGateway(unittest.TestCase):
    def setUp(self):
        self.now = [100.0]
        self.node = GenesisNode()
        self.node.bootstrap(timestamp=1)
        ix = indexer.Indexer()
        ix.index_ledger(self.node.ledger)
        self.gw = gw.Gateway(self.node, ix, clock=lambda: self.now[0], rate_limit=5, rate_window=60.0)
        self.aud = self.node.operator
        self.t_tx = identity.issue_capability(self.node.secret, self.aud, [gw.CAP_TX], not_before=0, expires=1000)
        self.t_anchor = identity.issue_capability(self.node.secret, self.aud, [gw.CAP_ANCHOR], not_before=0, expires=1000)
        self.t_rcpt = identity.issue_capability(self.node.secret, self.aud, [gw.CAP_RECEIPTS], not_before=0, expires=1000)
        self.t_admin = identity.issue_capability(self.node.secret, self.aud, [gw.CAP_ADMIN], not_before=0, expires=1000)
        for t in (self.t_tx, self.t_anchor, self.t_rcpt, self.t_admin):
            self.gw.add_token(t)
        self.auth = lambda t: {"Authorization": "Bearer " + t.id}

    def call(self, method, path, body=None, headers=None, query=None):
        raw = json.dumps(body).encode() if body is not None else None
        return self.gw.handle(method, path, query or {}, raw, headers or {})

    def test_reads_auth_writes_and_audit(self):
        status, p = self.call("GET", "/v1/status")
        self.assertEqual(status, 200)
        self.assertEqual(p["nodes"], 1)
        status, p = self.call("GET", "/v1/blocks", query={"kind": ["genesis"]})
        self.assertEqual(status, 200)
        self.assertEqual(len(p["blocks"]), 1)
        status, p = self.call("GET", "/v1/blocks/" + self.node.boot_node_id)
        self.assertEqual(status, 200)
        self.assertEqual(p["block"]["kind"], "genesis")
        self.assertEqual(self.call("GET", "/v1/blocks/" + "0" * 64)[0], 404)
        self.assertEqual(self.call("GET", "/v1/nope")[0], 404)
        self.assertEqual(self.call("DELETE", "/v1/status")[0], 405)
        status, p = self.call("GET", "/v1/state-root")
        self.assertEqual(p["state_root"], self.node.accounts.state_root())
        # ---- writes
        user, _ = new_keypair()
        user_hex = public_key(user).hex()
        self.node.mint_test_tokens(to=user_hex, amount="20", timestamp=2)
        t = sign_transaction(user, "transfer", self.node.operator, Amount.parse("5"), nonce=1, timestamp=3)
        body = {"tx": t.to_dict()}
        self.assertEqual(self.call("POST", "/v1/transactions", body)[0], 401)                      # no auth
        self.assertEqual(self.call("POST", "/v1/transactions", body, self.auth(self.t_anchor))[0], 403)  # wrong capability
        status, p = self.call("POST", "/v1/transactions", body, self.auth(self.t_tx))
        self.assertEqual((status, p["accepted"]), (202, True))
        self.assertEqual(self.call("POST", "/v1/transactions", body, self.auth(self.t_tx))[0], 409)  # duplicate
        status, p = self.call("POST", "/v1/transactions/anchor", {"timestamp": 4}, self.auth(self.t_anchor))
        self.assertEqual(status, 200)
        self.assertEqual(p["state_root"], self.node.accounts.state_root())
        self.assertEqual(p["count"], 1)
        # account endpoint includes supply-consistent balance and a verifiable proof
        status, p = self.call("GET", "/v1/accounts/" + self.node.operator)
        self.assertEqual(status, 200)
        self.assertEqual(p["balance"], "5")     # transfer 5; the 1 fee goes to the protocol fee account
        # receipts + verdict over the API
        r = channels.sign_receipt(user, "like", "post:1", nonce=0)
        self.node.rollup.validators = {self.node.operator}
        self.node.rollup.require_verdicts = True
        verdict = channels.sign_verdict(self.node.secret, r.id, 5_000, timestamp=5)
        status, p = self.call("POST", "/v1/receipts", {"receipt": r.to_dict(), "verdict": verdict.to_dict()},
                              self.auth(self.t_rcpt))
        self.assertEqual(status, 202)
        self.assertEqual(self.call("POST", "/v1/receipts", {"receipt": r.to_dict()}, self.auth(self.t_rcpt))[0], 409)
        status, p = self.call("POST", "/v1/receipts/anchor", {"timestamp": 6}, self.auth(self.t_anchor))
        self.assertEqual(status, 200)
        # audit log is admin-only and records every call
        self.assertEqual(self.call("GET", "/v1/audit")[0], 401)
        status, p = self.call("GET", "/v1/audit", headers=self.auth(self.t_admin))
        self.assertEqual(status, 200)
        paths = [e["path"] for e in p["audit"]]
        self.assertIn("/v1/status", paths)
        self.assertIn("/v1/transactions", paths)
        self.assertIn("anonymous", {e["actor"] for e in p["audit"]})
        self.assertIn(self.t_tx.id, {e["actor"] for e in p["audit"]})
        # token expiry
        self.now[0] = 5000.0
        t2 = sign_transaction(user, "transfer", self.node.operator, Amount.parse("1"), nonce=2, timestamp=7)
        self.assertEqual(self.call("POST", "/v1/transactions", {"tx": t2.to_dict()}, self.auth(self.t_tx))[0], 401)

    def test_rate_limit_and_body_limit(self):
        self.now[0] = 100.0
        for _ in range(5):
            self.assertEqual(self.call("GET", "/v1/audit", headers=self.auth(self.t_admin))[0], 200)
        self.assertEqual(self.call("GET", "/v1/audit", headers=self.auth(self.t_admin))[0], 429)
        self.now[0] = 200.0                                   # window passed
        self.assertEqual(self.call("GET", "/v1/audit", headers=self.auth(self.t_admin))[0], 200)
        big = b'{"x": "' + b"a" * (gw.MAX_BODY + 10) + b'"}'
        status, _ = self.gw.handle("POST", "/v1/transactions", {}, big, self.auth(self.t_tx))
        self.assertEqual(status, 413)
        self.assertEqual(self.gw.handle("POST", "/v1/transactions", {}, b"not json", self.auth(self.t_tx))[0], 400)

    def test_http_server_roundtrip(self):
        srv = gw.GatewayServer(self.gw, "127.0.0.1", 0)
        port = srv.start()
        try:
            base = f"http://127.0.0.1:{port}"
            with urlopen(base + "/v1/status", timeout=5) as r:
                self.assertEqual(r.status, 200)
                self.assertEqual(json.loads(r.read())["nodes"], 1)
            # unauthorised write
            req = Request(base + "/v1/transactions", data=b"{}", method="POST",
                          headers={"Content-Type": "application/json"})
            with self.assertRaises(HTTPError) as cm:
                urlopen(req, timeout=5)
            self.assertEqual(cm.exception.code, 401)
            # authorised write over real HTTP
            user, _ = new_keypair()
            self.node.mint_test_tokens(to=public_key(user).hex(), amount="10", timestamp=2)
            t = sign_transaction(user, "transfer", self.node.operator, Amount.parse("1"), nonce=1, timestamp=3)
            req = Request(base + "/v1/transactions", data=json.dumps({"tx": t.to_dict()}).encode(), method="POST",
                          headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.t_tx.id})
            with urlopen(req, timeout=5) as r:
                self.assertEqual(r.status, 202)
                self.assertTrue(json.loads(r.read())["accepted"])
            with urlopen(base + "/v1/blocks?limit=1", timeout=5) as r:
                self.assertEqual(len(json.loads(r.read())["blocks"]), 1)
            with self.assertRaises(HTTPError) as cm:
                urlopen(base + "/v1/unknown", timeout=5)
            self.assertEqual(cm.exception.code, 404)
        finally:
            srv.stop()


if __name__ == "__main__":
    unittest.main()

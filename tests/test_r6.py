"""R6 tests: WP-2c certificate finality tracker (conflict resolution, finality depth);
gateway validators/peers endpoints + CORS preflight; live explorer artifact checks."""
import json
import os
import sys
import unittest
from urllib.request import Request, urlopen

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from genesis3d import consensus_finality as cf, gateway as gw, p2p, transport, voting
from genesis3d.crypto import new_keypair, public_key
from genesis3d.graph import BlockNode, Coordinate, Ledger

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestFinalityTracker(unittest.TestCase):
    def setUp(self):
        self.keys = [new_keypair()[0] for _ in range(4)]
        self.vset = voting.ValidatorSet({public_key(k).hex(): 1 for k in self.keys}, quorum_bps=6667)
        self.other_vset = voting.ValidatorSet({public_key(new_keypair()[0]).hex(): 1}, quorum_bps=6667)
        sk, _ = new_keypair()
        lg = Ledger()
        self.g = BlockNode.create(Coordinate(0, "genesis", "root"), secret=sk)
        lg.add(self.g)
        self.b1 = BlockNode.create(Coordinate(1, "app", "a"), parents=(self.g.id,), secret=sk)
        lg.add(self.b1)
        self.b2 = BlockNode.create(Coordinate(2, "app", "a"), parents=(self.b1.id,), secret=sk)
        lg.add(self.b2)
        self.fork = BlockNode.create(Coordinate(2, "app", "b"), parents=(self.b1.id,), secret=sk)  # competing block
        lg.add(self.fork)
        self.ledger = lg

    def cert(self, block_id, height, view, signers=3):
        votes = [voting.sign_vote(k, block_id, height=height, view=view) for k in self.keys[:signers]]
        return voting.collect_certificate(self.vset, votes, block_id, height, view)

    def test_accept_reject_conflict_and_finality(self):
        tr = cf.FinalityTracker(self.vset)
        c2 = self.cert(self.b2.id, 2, 0)
        self.assertIsNotNone(c2)
        self.assertEqual(tr.submit(c2, self.ledger), (True, "accepted"))
        self.assertEqual(tr.submit(c2, self.ledger), (True, "duplicate certificate ignored"))
        # conflicting certificate for a different block at the same (height, view) is rejected
        c_fork = self.cert(self.fork.id, 2, 0)
        ok, reason = tr.submit(c_fork, self.ledger)
        self.assertFalse(ok)
        self.assertIn("conflict", reason)
        self.assertEqual(len(tr.conflicts), 1)
        self.assertEqual(tr.conflicts[0]["kept"], self.b2.id)
        self.assertEqual(tr.certificates[(2, 0)].block_id, self.b2.id)
        # certificate for the same block in a later view is stored separately
        c2v1 = self.cert(self.b2.id, 2, 1)
        self.assertEqual(tr.submit(c2v1, self.ledger), (True, "accepted"))
        # wrong height / unknown block / wrong validator set rejected
        bad_h = self.cert(self.b2.id, 5, 2)
        self.assertEqual(tr.submit(bad_h, self.ledger), (False, "certificate height does not match ledger"))
        unknown = self.cert("cd" * 32, 2, 3)
        self.assertEqual(tr.submit(unknown, self.ledger), (False, "certified block unknown to this ledger"))
        self.assertEqual(cf.FinalityTracker(self.other_vset).submit(c2, self.ledger)[0], False)
        # finality: highest certified block = b2@2; depth 1 -> b2 not final, parent b1 and genesis are
        fin = tr.finalised(self.ledger, depth=1)
        self.assertEqual(fin["certified"]["block_id"], self.b2.id)
        self.assertNotIn(self.b2.id, fin["finalised"])
        self.assertIn(self.b1.id, fin["finalised"])
        self.assertIn(self.g.id, fin["finalised"])
        fin0 = tr.finalised(self.ledger, depth=0)
        self.assertIn(self.b2.id, fin0["finalised"])
        # below quorum never becomes a certificate
        self.assertIsNone(self.cert(self.g.id, 0, 0, signers=2))


class TestGatewayR6(unittest.TestCase):
    def setUp(self):
        from genesis3d.node import GenesisNode
        self.node = GenesisNode()
        self.node.bootstrap(timestamp=1)
        keys = [new_keypair()[0] for _ in range(3)]
        self.vset = voting.ValidatorSet({public_key(k).hex(): 1 for k in keys}, quorum_bps=6667)
        self.net = transport.SocketNetwork()
        self.svc = p2p.P2PService("node-1", self.node.ledger, self.node.secret, self.net)
        self.gw = gw.Gateway(self.node, None, vset=self.vset, p2p_service=self.svc)

    def tearDown(self):
        self.net.stop()

    def test_validators_peers_and_cors(self):
        srv = gw.GatewayServer(self.gw, "127.0.0.1", 0, allowed_origins=["*"])
        port = srv.start()
        try:
            base = f"http://127.0.0.1:{port}"
            with urlopen(Request(base + "/v1/validators", headers={"Origin": "http://localhost"}), timeout=5) as r:
                d = json.loads(r.read())
                self.assertEqual(r.headers.get("Access-Control-Allow-Origin"), "*")   # dev policy: wildcard
            self.assertEqual(d["total_power"], 3)
            self.assertEqual(d["quorum_power"], 3)   # > 2/3 of 3 = 3 (strict)
            self.assertEqual(d["quorum_bps"], 6667)
            self.assertEqual(len(d["members"]), 3)
            with urlopen(base + "/v1/peers", timeout=5) as r:
                self.assertEqual(json.loads(r.read())["peers"], [])
            # CORS preflight
            req = Request(base + "/v1/transactions", method="OPTIONS",
                          headers={"Origin": "http://localhost", "Access-Control-Request-Method": "POST"})
            with urlopen(req, timeout=5) as r:
                self.assertEqual(r.status, 204)
                self.assertEqual(r.headers.get("Access-Control-Allow-Origin"), "*")
                self.assertIn("Authorization", r.headers.get("Access-Control-Allow-Headers", ""))
            # gateway without attachments reports unavailable
            bare = gw.Gateway(self.node, None)
            self.assertEqual(bare.handle("GET", "/v1/validators")[0], 503)
            self.assertEqual(bare.handle("GET", "/v1/peers")[0], 503)
        finally:
            srv.stop()


class TestLiveExplorerArtifact(unittest.TestCase):
    def test_live_page_uses_gateway_endpoints(self):
        with open(os.path.join(ROOT, "app", "live.html"), encoding="utf-8") as f:
            html = f.read()
        for needle in ("/v1/status", "/v1/state-root", "/v1/blocks", "/v1/accounts/", "/v1/validators",
                       "/v1/peers", "/v1/search", "/v1/transactions", "/v1/audit", "fetch(", "Authorization"):
            self.assertIn(needle, html, needle)
        self.assertNotIn("__SNAPSHOT__", html)


if __name__ == "__main__":
    unittest.main()

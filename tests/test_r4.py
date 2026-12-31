"""R4 tests: WP-1b tx integration into GenesisNode, WP-4 signed trust verdicts,
WP-2b validator voting + quorum certificates, WP-5 SQLite indexer."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from genesis3d import channels, finality, indexer, merkle, tx, voting
from genesis3d.amount import Amount, UNIT
from genesis3d.crypto import new_keypair, public_key
from genesis3d.graph import BlockNode, Coordinate, Ledger
from genesis3d.node import GenesisNode
from genesis3d.recursive import build_manifest


class TestTxIntegration(unittest.TestCase):
    def test_pool_batch_state_root_supply_and_restart(self):
        node = GenesisNode()
        node.bootstrap(timestamp=1)
        user, _ = new_keypair()
        other, _ = new_keypair()
        user_hex, other_hex = public_key(user).hex(), public_key(other).hex()
        # protocol issuance (test asset) via signed mint tx
        node.mint_test_tokens(to=user_hex, amount="100", timestamp=2)
        self.assertEqual(node.accounts.balance(user_hex), Amount.parse("100"))
        self.assertEqual(node.accounts.balance(node.operator), Amount(0))
        # valid transfer + invalid ones
        good = tx.sign_transaction(user, "transfer", other_hex, Amount.parse("30"), nonce=1,
                                   fee=Amount.parse("1"), timestamp=3)
        bad_nonce = tx.sign_transaction(user, "transfer", other_hex, Amount.parse("5"), nonce=7, timestamp=3)
        too_much = tx.sign_transaction(user, "transfer", other_hex, Amount.parse("1000"), nonce=2, timestamp=3)
        wrong_net = tx.sign_transaction(user, "transfer", other_hex, Amount.parse("5"), nonce=2,
                                        network="other-net", timestamp=3)
        self.assertTrue(node.submit_tx(good))
        self.assertFalse(node.submit_tx(good))                      # duplicate submission refused
        self.assertFalse(node.submit_tx(wrong_net))                 # network separation
        self.assertTrue(node.submit_tx(bad_nonce))
        self.assertTrue(node.submit_tx(too_much))
        self.assertEqual(len(node.tx_pool), 3)
        # persistence mid-pool (before anchoring)
        state = json.loads(json.dumps(node.to_state()))
        restored = GenesisNode.from_state(state)
        self.assertEqual(len(restored.tx_pool), 3)
        self.assertEqual(restored.accounts.state_root(), node.accounts.state_root())
        # anchor batch
        block = node.anchor_txs(timestamp=4)
        self.assertTrue(block.verify())
        self.assertEqual(block.kind, "tx-batch")
        self.assertEqual(block.tx_root, merkle.merkle_root([bytes.fromhex(good.id)]))
        self.assertEqual(block.content_root, block.tx_root)
        self.assertEqual(block.state_root, node.accounts.state_root())
        self.assertEqual(block.payload["count"], 1)
        self.assertEqual(block.payload["rejected"], 2)
        self.assertEqual(node.tx_pool, [])
        # supply conservation: 100 issued = 69 user + 30 other + 1 fee account
        total = sum(a["balance"] for a in node.accounts.accounts.values())
        self.assertEqual(total, 100 * UNIT)
        self.assertEqual(node.accounts.balance(user_hex), Amount.parse("69"))
        self.assertEqual(node.accounts.balance(other_hex), Amount.parse("30"))
        self.assertEqual(node.accounts.balance(tx.FEE_ACCOUNT), Amount.parse("1"))
        # state root inclusion proof verifies against the anchored root
        proof, idx = node.accounts.account_proof(other_hex)
        self.assertTrue(node.accounts.verify_account(other_hex, proof, idx, block.state_root))
        # duplicate anchor of the same tx is impossible (pool cleared, tx seen)
        self.assertFalse(node.submit_tx(good))
        with self.assertRaises(Exception):
            node.anchor_txs()
        # restart recovery: state, history and state root survive
        r2 = GenesisNode.from_state(json.loads(json.dumps(node.to_state())))
        self.assertEqual(r2.accounts.state_root(), node.accounts.state_root())
        self.assertEqual(r2.tx_history, node.tx_history)
        self.assertEqual(len(r2.tx_batches), 1)
        self.assertEqual(r2.status(), node.status())
        # deterministic replay of the applied tx list reproduces the state root
        mint_tx = tx.sign_transaction(node.secret, "mint", user_hex, Amount.parse("100"), nonce=1, timestamp=2,
                                      data={"purpose": "test-asset emission"})
        replayed = tx.replay([mint_tx, good], operator=node.operator)
        self.assertEqual(replayed.state_root(), node.accounts.state_root())


class TestTrustVerdicts(unittest.TestCase):
    def test_signed_verdicts_bound_to_validator_policy_and_receipt(self):
        validator_sk, _ = new_keypair()
        validator2_sk, _ = new_keypair()
        user_sk, _ = new_keypair()
        vset = {public_key(validator_sk).hex()}
        rw = channels.InteractionRewards(Amount.parse("100"))
        ru = channels.InteractionRollup(rewards=rw, validators=vset, require_verdicts=True)
        r = channels.sign_receipt(user_sk, "like", "post:1", nonce=0)
        # no verdict -> refused when require_verdicts
        self.assertFalse(ru.submit(r))
        # verdict from an authorised validator
        v = channels.sign_verdict(validator_sk, r.id, 8_000, policy_id="poc-v1", timestamp=10)
        self.assertTrue(v.verify())
        self.assertTrue(ru.submit(r, verdict=v))
        self.assertEqual(ru._pending_trust[r.id], 8_000)
        self.assertEqual(ru._pending_verdict[r.id], v.id)
        # verdict from an unauthorised validator is refused
        r2 = channels.sign_receipt(user_sk, "like", "post:2", nonce=1)
        v2 = channels.sign_verdict(validator2_sk, r2.id, 10_000)
        self.assertFalse(ru.submit(r2, verdict=v2))
        # verdict for a different receipt is refused
        v_wrong = channels.sign_verdict(validator_sk, r2.id, 10_000)
        self.assertFalse(ru.submit(r, verdict=v_wrong))
        # tampered verdict is refused
        bad = channels.TrustVerdict(**{**v2.__dict__, "trust_bps": 9_000})
        self.assertFalse(bad.verify())
        # anchor: rewards use the verdict's trust (8000 bps of a 1bp-like = 0.008 GEN)
        lg = Ledger()
        lsk, _ = new_keypair()
        g = BlockNode.create(Coordinate(0, "genesis", "root"), secret=lsk)
        lg.add(g)
        node = ru.anchor(lg, lsk, timestamp=11)
        self.assertIn(v.id, node.payload["verdict_ids"])
        self.assertEqual(rw.by_actor[(0, public_key(user_sk).hex())], Amount.parse("0.008").atomic)
        # verdict id does not survive anchoring in pending state
        self.assertEqual(ru._pending_verdict, {})


class TestValidatorVoting(unittest.TestCase):
    def setUp(self):
        self.keys = [new_keypair()[0] for _ in range(4)]
        self.members = {public_key(k).hex(): 1 for k in self.keys}
        self.vset = voting.ValidatorSet(members=self.members, quorum_bps=6667)
        self.block = "a" * 64

    def test_quorum_certificate_and_verification(self):
        self.assertEqual(self.vset.total_power, 4)
        self.assertEqual(self.vset.quorum_power, 3)          # > 2/3 of 4 = 3
        votes = [voting.sign_vote(k, self.block, height=5, view=1, timestamp=1) for k in self.keys[:3]]
        cert = voting.collect_certificate(self.vset, votes, self.block, height=5, view=1)
        self.assertIsNotNone(cert)
        self.assertEqual(cert.weight, 3)
        self.assertTrue(cert.verify(self.vset))
        # below quorum -> no certificate (safety over liveness under partition)
        self.assertIsNone(voting.collect_certificate(self.vset, votes[:2], self.block, height=5, view=1))
        # duplicate votes from the same validator are not double counted
        w, valid = voting.tally(self.vset, votes[:1] * 5, self.block, view=1)
        self.assertEqual((w, len(valid)), (1, 1))
        # non-member votes are ignored
        outsider = new_keypair()[0]
        w, _ = voting.tally(self.vset, votes + [voting.sign_vote(outsider, self.block, 5, 1)], self.block, view=1)
        self.assertEqual(w, 3)
        # tampered certificate rejected
        bad_votes = list(cert.votes)
        bad_votes[0] = voting.Vote(**{**bad_votes[0].__dict__, "view": 2})
        bad_cert = voting.VoteCertificate(block_id=cert.block_id, height=cert.height, view=cert.view,
                                          votes=tuple(bad_votes), weight=cert.weight)
        self.assertFalse(bad_cert.verify(self.vset))
        # votes for a different block cannot be combined into a certificate
        other_block = "b" * 64
        mixed = votes[:2] + [voting.sign_vote(self.keys[2], other_block, 5, 1)]
        self.assertIsNone(voting.collect_certificate(self.vset, mixed, self.block, height=5, view=1))
        # validator loss then recovery: 2 offline -> no cert; back online -> cert
        self.assertIsNone(voting.collect_certificate(self.vset, votes[:2], self.block, 5, 1))
        self.assertIsNotNone(voting.collect_certificate(self.vset, votes, self.block, 5, 1))
        # validator set persistence
        vset2 = voting.ValidatorSet.from_dict(json.loads(json.dumps(self.vset.to_dict())))
        self.assertTrue(cert.verify(vset2))
        with self.assertRaises(voting.VotingError):
            voting.ValidatorSet(members={"x": 1})
        # equivocation detection hook from finality still works on the same ledger format
        self.assertTrue(hasattr(finality, "equivocation_evidence"))


class TestIndexer(unittest.TestCase):
    def test_index_search_pagination_consistency_rebuild_and_reopen(self):
        node = GenesisNode()
        node.bootstrap(timestamp=1)
        site = node.register_site("Acme", domain="acme.test", timestamp=2)
        node.publish_page(site.site_id, "/", "Home", "<h1>Acme</h1>", timestamp=3)
        user, _ = new_keypair()
        node.mint_test_tokens(to=public_key(user).hex(), amount="50", timestamp=4)
        t = tx.sign_transaction(user, "transfer", node.operator, Amount.parse("5"), nonce=1, timestamp=5)
        node.submit_tx(t)
        node.anchor_txs(timestamp=6)
        manifest = build_manifest(node.secret, "acme", [{"path": "index.html", "kind": "file",
                                                          "content_cid": "1" * 64}], timestamp=7)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "index.sqlite")
            ix = indexer.Indexer(path)
            self.assertEqual(ix.index_ledger(node.ledger), len(node.ledger.nodes))
            ix.index_txs([t])
            ix.index_manifests([manifest])
            self.assertTrue(ix.consistency(node.ledger))
            self.assertEqual(ix.count("nodes"), len(node.ledger.nodes))
            self.assertEqual(ix.count("txs"), 1)
            # search / filter / pagination
            self.assertEqual(len(ix.search(q="page-revision")), 1)
            self.assertEqual(len(ix.search(namespace=site.site_id)), 1)
            self.assertEqual(len(ix.search(kind="tx-batch")), 1)
            page1 = ix.search(limit=2, offset=0)
            page2 = ix.search(limit=2, offset=2)
            self.assertEqual(len(page1), 2)
            self.assertFalse({r["id"] for r in page1} & {r["id"] for r in page2})
            self.assertEqual(ix.txs_by_account(public_key(user).hex())[0]["kind"], "transfer")
            self.assertEqual(ix.get_node(node.boot_node_id)["kind"], "genesis")
            # tampering the index is detected against authoritative ledger state
            ix.conn.execute("DELETE FROM nodes WHERE kind='tx-batch'")
            ix.conn.commit()
            self.assertFalse(ix.consistency(node.ledger))
            ix.rebuild(node.ledger, txs=[t], manifests=[manifest])
            self.assertTrue(ix.consistency(node.ledger))
            self.assertEqual(ix.count("txs"), 1)
            ix.close()
            # reopen after restart: data persists
            ix2 = indexer.Indexer(path)
            self.assertTrue(ix2.consistency(node.ledger))
            self.assertEqual(ix2.count("manifests"), 1)
            ix2.close()
        # in-memory indexer rebuild from scratch is deterministic
        ix3 = indexer.Indexer()
        n = ix3.rebuild(node.ledger)
        self.assertEqual(n, len(node.ledger.nodes))
        self.assertTrue(ix3.consistency(node.ledger))
        ix3.close()


if __name__ == "__main__":
    unittest.main()

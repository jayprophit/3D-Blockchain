#!/usr/bin/env python3
"""Reproducible qualification run for GENESIS 3D Blockchain.

Runs the whole unittest suite test-by-test, performs dependency / licence /
artifact integrity checks, and writes a machine-readable evidence manifest:

    evidence/ci-report.json

Exit code 0 only if every gate passes. Standard library only.

Usage:
    python3 tools/ci_report.py [--out evidence/ci-report.json] [--skip-tests]
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import os
import platform
import sys
import time
import unittest
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

GATES = [
    "unit_tests",
    "cryptographic_correctness",
    "consensus_invariants",
    "ledger_persistence",
    "restart_recovery",
    "dependency_check",
    "licence_check",
    "artifact_integrity",
    "explorer_functionality",
    "cross_platform_api",
    "state_integrity",
    "typed_edges",
    "recursive_manifests",
    "p2p_sync",
    "tx_integration",
    "trust_verdicts",
    "validator_voting",
    "indexer",
    "socket_transport",
    "gateway_api",
    "finality_tracker",
    "live_explorer",
    "finality_rules_v2",
    "gateway_security",
    "finality_r8",
    "audit_chain",
]


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def tracked_files() -> list[str]:
    out = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", ".pytest_cache", "evidence", ".pi", "node_modules")]
        for fn in files:
            if fn.endswith((".py", ".md", ".html", ".json", ".yml", ".yaml", ".txt")) and not fn.endswith(".tmp"):
                out.append(os.path.relpath(os.path.join(base, fn), ROOT).replace(os.sep, "/"))
    return sorted(out)


def run_tests() -> dict:
    loader = unittest.TestLoader()
    suite = loader.discover(os.path.join(ROOT, "tests"))
    results = []

    def flatten(s):
        for t in s:
            if isinstance(t, unittest.TestSuite):
                yield from flatten(t)
            else:
                yield t

    for test in flatten(suite):
        name = test.id()
        buf = io.StringIO()
        t0 = time.time()
        res = unittest.TestResult()
        test.run(res)
        dt = round(time.time() - t0, 4)
        passed = res.wasSuccessful()
        detail = ""
        if not passed:
            detail = (buf.getvalue() + "\n".join(str(e[1]) for e in res.errors + res.failures))[:1200]
        results.append({"test": name, "passed": passed, "seconds": dt, "detail": detail})
    return {"total": len(results), "passed": sum(1 for r in results if r["passed"]),
            "failed": sum(1 for r in results if not r["passed"]),
            "seconds": round(sum(r["seconds"] for r in results), 2),
            "results": results}


def check_dependencies() -> dict:
    """Every import in genesis3d/, tools/ and tests/ must be stdlib or local."""
    stdlib = set(getattr(sys, "stdlib_module_names", set())) | {"unittest", "__future__"}
    local = {"genesis3d", "tools", "tests", "genesis_cli", "build_app", "ci_report", "sample_graph"}
    third_party: dict[str, list[str]] = {}
    for rel in tracked_files():
        if not rel.endswith(".py"):
            continue
        with open(os.path.join(ROOT, rel), "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), rel)
        for node in ast.walk(tree):
            mods: list[str] = []
            if isinstance(node, ast.Import):
                mods = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                mods = [node.module.split(".")[0]]
            for m in mods:
                if m not in stdlib and m not in local:
                    third_party.setdefault(m, []).append(rel)
    return {"passed": len(third_party) == 0, "third_party_imports": third_party,
            "declared_runtime_dependencies": [], "stdlib_only": len(third_party) == 0}


def check_licences() -> dict:
    findings = []
    lic_path = os.path.join(ROOT, "LICENSE")
    mit = os.path.exists(lic_path) and "MIT License" in open(lic_path, encoding="utf-8").read()
    findings.append({"component": "genesis3d (repository code)", "licence": "MIT" if mit else "MISSING",
                     "status": "ok" if mit else "fail"})
    explorer = os.path.join(ROOT, "explorer", "index.html")
    three = os.path.exists(explorer) and "cdnjs.cloudflare.com/ajax/libs/three.js" in open(explorer, encoding="utf-8").read()
    findings.append({"component": "three.js (explorer, CDN)", "licence": "MIT",
                     "status": "ok" if three else "not-present"})
    ok = all(f["status"] in ("ok", "not-present") for f in findings)
    return {"passed": ok, "findings": findings,
            "note": "Pure-Python secp256k1/Ed25519 are original implementations; use libsecp256k1/libsodium before production."}


def check_artifacts() -> dict:
    expected = [
        "README.md", "AGENTS.md", "LICENSE",
        "genesis3d/amount.py", "genesis3d/crypto.py", "genesis3d/graph.py", "genesis3d/storage.py",
        "genesis3d/sites.py", "genesis3d/consensus.py", "genesis3d/economy.py", "genesis3d/nostr.py",
        "genesis3d/channels.py", "genesis3d/identity.py", "genesis3d/services.py", "genesis3d/node.py",
        "genesis3d/merkle.py", "genesis3d/tx.py", "genesis3d/edges.py", "genesis3d/recursive.py",
        "genesis3d/finality.py", "genesis3d/p2p.py", "genesis3d/voting.py", "genesis3d/indexer.py",
        "genesis3d/transport.py", "genesis3d/gateway.py", "genesis3d/consensus_finality.py",
        "tests/test_genesis3d.py", "tests/test_r3.py", "tests/test_r4.py", "tests/test_r5.py", "tests/test_r6.py", "tests/test_r7.py", "tests/test_r8.py",
        "tools/bench.py", "evidence/bench-latest.json",
        "explorer/index.html", "app/live.html",
        "docs/reports/CHECKPOINT-R5.md", "docs/reports/CHECKPOINT-R6.md", "docs/reports/CHECKPOINT-R7.md", "docs/reports/CHECKPOINT-R8.md",
        "docs/architecture/CONSENSUS_SPEC.md", "docs/security/INCIDENT-3DP-F001.md",
        "docs/reports/CHECKPOINT-R4.md",
        "docs/architecture/3D_Blockchain_Design_Overview.md",
        "docs/specifications/GENESIS_MASTER_SPEC.md",
        "docs/research/INTERNET_CENTRALISED_VS_DECENTRALISED.md",
        "docs/research/BLOCKCHAIN_AND_NOSTR.md",
        "docs/research/FULL_STACK_CATALOGUE.md",
        "docs/architecture/MULTIDIMENSIONAL_LEDGER_SPEC.md",
        "docs/architecture/LAYER_MODEL_24.md",
        "docs/architecture/3DPLUS_MYCELIUM_SPEC.md",
        "docs/architecture/RECURSIVE_BLOCK_SPEC.md",
        "docs/architecture/LAYER_MODEL_48.md",
        ".github/workflows/ci.yml",
    ]
    missing = [p for p in expected if not os.path.exists(os.path.join(ROOT, p))]
    return {"passed": not missing, "missing": missing, "expected_count": len(expected)}


def check_explorer() -> dict:
    """Functional check of the explorer artifact: embedded graph data parses and is consistent."""
    path = os.path.join(ROOT, "explorer", "index.html")
    if not os.path.exists(path):
        return {"passed": False, "error": "explorer/index.html missing"}
    html = open(path, encoding="utf-8").read()
    try:
        start = html.index("const GRAPH = ") + len("const GRAPH = ")
        end = html.index(";\n", start)
        graph = json.loads(html[start:end])
    except Exception as e:  # noqa: BLE001
        return {"passed": False, "error": f"graph data parse: {e}"}
    checks = {
        "has_threejs": "three.min.js" in html,
        "nodes": len(graph.get("nodes", [])),
        "links": len(graph.get("links", [])),
        "all_nodes_have_xyz": all(all(k in n for k in ("x", "y", "z")) for n in graph.get("nodes", [])),
        "ids_unique": len({n["id"] for n in graph.get("nodes", [])}) == len(graph.get("nodes", [])),
        "links_resolve": all(any(l["source"] == n["id"] for n in graph["nodes"]) and
                             any(l["target"] == n["id"] for n in graph["nodes"]) for l in graph.get("links", [])),
    }
    ok = checks["has_threejs"] and checks["all_nodes_have_xyz"] and checks["ids_unique"] and checks["links_resolve"] and checks["nodes"] > 0
    return {"passed": ok, "checks": checks}


def check_cross_platform_api() -> dict:
    """Import every module and exercise the public API without OS-specific calls."""
    try:
        import genesis3d  # noqa: F401
        from genesis3d import amount, channels, consensus, crypto, economy, graph, identity, nostr, services, sites, storage, node, edges, finality, merkle, p2p, recursive, tx, voting, indexer, transport, gateway, consensus_finality  # noqa: F401
        mods = ["amount", "channels", "consensus", "crypto", "economy", "graph", "identity", "nostr",
                "services", "sites", "storage", "node", "edges", "finality", "merkle", "p2p", "recursive", "tx", "voting", "indexer", "transport", "gateway", "consensus_finality"]
        missing = [m for m in mods if not hasattr(genesis3d, m)]
        return {"passed": not missing, "missing_exports": missing, "python": platform.python_version(),
                "platform": platform.system()}
    except Exception as e:  # noqa: BLE001
        return {"passed": False, "error": repr(e)}


def gate_map(results: dict) -> dict:
    """Map individual test groups onto the qualification gates."""
    def group(prefix: str) -> bool:
        rs = [r for r in results["results"] if prefix in r["test"]]
        return bool(rs) and all(r["passed"] for r in rs)

    return {
        "cryptographic_correctness": group("TestCrypto") and group("TestNostrBridge") and group("TestIdentity"),
        "consensus_invariants": group("TestConsensus") and group("TestGraph"),
        "ledger_persistence": group("TestNodePersistenceAndIntegration"),
        "restart_recovery": group("test_persistence_and_restart_recovery"),
        "state_integrity": group("TestTransactions") and group("TestMerkle"),
        "typed_edges": group("TestTypedMultigraphEdges"),
        "recursive_manifests": group("TestRecursiveManifests"),
        "p2p_sync": group("TestP2PSync"),
        "tx_integration": group("TestTxIntegration"),
        "trust_verdicts": group("TestTrustVerdicts"),
        "validator_voting": group("TestValidatorVoting"),
        "indexer": group("TestIndexer"),
        "socket_transport": group("TestSocketTransportAndVoteGossip"),
        "gateway_api": group("TestGateway"),
        "finality_tracker": group("TestFinalityTracker"),
        "live_explorer": group("TestLiveExplorerArtifact") and group("TestGatewayR6"),
        "finality_rules_v2": group("TestFinalityRulesV2"),
        "gateway_security": group("TestGatewaySecurityR7"),
        "finality_r8": group("TestFinalityR8"),
        "audit_chain": group("TestAuditChainR8"),
    }


def git_head() -> dict:
    try:
        with open(os.path.join(ROOT, ".git", "HEAD"), encoding="utf-8") as f:
            head = f.read().strip()
        if head.startswith("ref: "):
            ref = head[5:]
            p = os.path.join(ROOT, ".git", *ref.split("/"))
            sha = open(p, encoding="utf-8").read().strip() if os.path.exists(p) else ""
            return {"branch": ref.split("/")[-1], "commit": sha}
        return {"branch": "(detached)", "commit": head}
    except OSError:
        return {"branch": "", "commit": ""}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "evidence", "ci-report.json"))
    ap.add_argument("--skip-tests", action="store_true")
    args = ap.parse_args()

    started = datetime.now(timezone.utc).isoformat()
    tests = {"total": 0, "passed": 0, "failed": 0, "seconds": 0.0, "results": [],
             "skipped": bool(args.skip_tests)} if args.skip_tests else run_tests()
    deps = check_dependencies()
    lic = check_licences()
    art = check_artifacts()
    exp = check_explorer()
    xp = check_cross_platform_api()
    gm = gate_map(tests) if not args.skip_tests else {k: None for k in ("cryptographic_correctness", "consensus_invariants", "ledger_persistence", "restart_recovery", "state_integrity", "typed_edges", "recursive_manifests", "p2p_sync", "tx_integration", "trust_verdicts", "validator_voting", "indexer", "socket_transport", "gateway_api", "finality_tracker", "live_explorer", "finality_rules_v2", "gateway_security", "finality_r8", "audit_chain")}

    gates = {
        "unit_tests": (tests["failed"] == 0) if not args.skip_tests else None,
        "cryptographic_correctness": gm["cryptographic_correctness"],
        "consensus_invariants": gm["consensus_invariants"],
        "ledger_persistence": gm["ledger_persistence"],
        "restart_recovery": gm["restart_recovery"],
        "dependency_check": deps["passed"],
        "licence_check": lic["passed"],
        "artifact_integrity": art["passed"],
        "explorer_functionality": exp["passed"],
        "cross_platform_api": xp["passed"],
        "state_integrity": gm["state_integrity"],
        "typed_edges": gm["typed_edges"],
        "recursive_manifests": gm["recursive_manifests"],
        "p2p_sync": gm["p2p_sync"],
        "tx_integration": gm["tx_integration"],
        "trust_verdicts": gm["trust_verdicts"],
        "validator_voting": gm["validator_voting"],
        "indexer": gm["indexer"],
        "socket_transport": gm["socket_transport"],
        "gateway_api": gm["gateway_api"],
        "finality_tracker": gm["finality_tracker"],
        "live_explorer": gm["live_explorer"],
        "finality_rules_v2": gm["finality_rules_v2"],
        "gateway_security": gm["gateway_security"],
        "finality_r8": gm["finality_r8"],
        "audit_chain": gm["audit_chain"],
    }
    failed_gates = [k for k, v in gates.items() if v is False]

    manifest = sorted(({"path": p, "sha256": sha256_file(os.path.join(ROOT, p))} for p in tracked_files()),
                      key=lambda x: x["path"])
    report = {
        "schema": "genesis3d.ci-report.v1",
        "project": "genesis3d",
        "started_at": started,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "git": git_head(),
        "environment": {"python": platform.python_version(), "implementation": platform.python_implementation(),
                        "platform": platform.platform(), "machine": platform.machine()},
        "gates": gates,
        "failed_gates": failed_gates,
        "tests": {k: v for k, v in tests.items() if k != "results"},
        "test_results": tests["results"],
        "checklist": {
            "unit_tests": "unittest suite (tests/test_genesis3d.py)",
            "integration_tests": "TestNodePersistenceAndIntegration.end-to-end snapshot",
            "cryptographic_correctness": "Ed25519, BIP-340 Schnorr vector 0, NIP-01 ids, receipts, DID rotation",
            "consensus_invariants": "PoS/DPoS/PoA/PoC/PoH/PoW-lite; graph order/integrity/x-increase",
            "ledger_persistence": "GenesisNode.save/load JSON snapshot",
            "restart_recovery": "pending receipts, nonce/replay locks, rewards survive restart",
            "dependency_checks": "stdlib-only import scan",
            "licence_checks": "LICENSE MIT + CDN component; advisory only",
            "cross_platform_compatibility": "import/API smoke on Python 3.11-3.13, ubuntu/macos/windows in workflow",
            "api_and_explorer_functionality": "explorer embedded graph JSON parses & links resolve",
            "state_integrity": "signed tx envelopes, network binding, nonce/atomicity, Merkle state root + inclusion proofs, deterministic replay",
            "typed_edges": "3D+ typed multidigraph edge records: parallel pipelines, unlimited degree, revocation/versioning, anchoring",
            "recursive_manifests": "recursive domain manifests: nested manifests, versioning, shared components, cycle rejection",
            "p2p_sync": "authenticated peer messages, 3-node sync, partition/heal recovery, forged-message rejection",
            "tx_integration": "GenesisNode tx pool, tx-batch node with tx_root/state_root, supply conservation, duplicate/invalid rejection, restart recovery",
            "trust_verdicts": "signed TrustVerdict bound to validator + policy + receipt; unauthorised/tampered/wrong-receipt verdicts refused",
            "validator_voting": "ValidatorSet, signed votes, quorum certificates, partition/no-quorum -> no certificate, recovery, verification",
            "indexer": "SQLite indexer: nodes/txs/manifests, search/filter/pagination, consistency check, rebuild, reopen",
            "socket_transport": "TCP loopback transport: framed signed peer messages, sync, partition/heal, vote gossip + certificate, malformed-frame drop",
            "gateway_api": "HTTP v1 JSON API: reads, capability-token writes, rate limit, body limit, audit log, server roundtrip",
            "finality_tracker": "certificate finality: accept/duplicate/conflict-rejected, quorum/wrong-set/unknown-block rejection, depth finality",
            "live_explorer": "gateway validators/peers endpoints + CORS preflight; app/live.html wired to /v1 endpoints via fetch",
            "finality_rules_v2": "cross-view conflict, incompatible ancestry, rollback prevention, scope, persistence of certificates/conflicts",
            "gateway_security": "CORS policy (loopback default, explicit allow-list, preflight refusal), token revocation, admin index rebuild, indexer_consistent",
            "finality_r8": "FIN-010 no scope override, FIN-011 late ancestor vs rollback, FIN-012 restored-state validation against ledger",
            "audit_chain": "tamper-evident audit hash chain: prev link + hash, alteration/deletion detection",
        },
        "evidence": {"files": manifest, "count": len(manifest)},
        "advisory": [
            "Prototype only: no network consensus, no live financial issuance (GEN is a test asset).",
            "Pure-Python Ed25519 and secp256k1 are not constant-time; replace with vetted native libraries before production.",
            "channels.py is signed-receipt batching + anchoring, NOT a qualified optimistic/validity rollup.",
        ],
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, sort_keys=True)

    print(f"genesis3d CI report — {args.out}")
    print(f"  tests: {report['tests']['passed']}/{report['tests']['total']} passed in {report['tests']['seconds']}s")
    for k, v in gates.items():
        print(f"  gate {k}: {'PASS' if v else ('SKIP' if v is None else 'FAIL')}")
    print(f"  evidence files: {len(manifest)}")
    return 0 if not failed_gates else 1


if __name__ == "__main__":
    sys.exit(main())

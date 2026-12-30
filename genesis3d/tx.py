"""WP-1: signed, versioned transaction envelopes and deterministic account state.

Envelope (canonical JSON, domain-separated):

    version, network, kind ("transfer" | "mint"), sender, recipient,
    amount (atomic int), fee (atomic int), nonce, timestamp, data, signature

* `id` = SHA-256(canonical header)  — header excludes `signature`.
* `signature` = Ed25519(sender_key, id_bytes) over the domain-tagged header.
* **Network id** (`network`) is bound into the header: a testnet signature can
  never replay on mainnet.
* **Nonce**: strictly `state.nonce(sender) + 1`; replay or gaps are rejected.
* **Atomic apply**: `AccountState.apply` validates and mutates or raises without
  changing state.
* **State root**: Merkle root over sorted account leaves
  `addr_hex || balance(16 bytes) || nonce(8 bytes)` with inclusion proofs.
* Deterministic reconstruction: state is a pure fold over an ordered tx list.

Test assets only — GEN has no monetary value in this prototype.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from . import merkle
from .amount import Amount, U128_MAX, ZERO
from .crypto import hash_obj, public_key, sign, verify

DOMAIN_TX = "genesis3d.tx.v1"
TX_VERSION = 1
DEFAULT_NETWORK = "genesis-3d-testnet-1"
KINDS = ("transfer", "mint")
MAX_DATA_BYTES = 1024
FEE_ACCOUNT = hashlib.sha256(b"genesis3d.fee.account").hexdigest()  # protocol fee account (32-byte hex)


class TxError(ValueError):
    pass


@dataclass(frozen=True)
class Transaction:
    version: int
    network: str
    kind: str
    sender: str          # hex Ed25519 public key (or "network" for protocol emissions)
    recipient: str       # hex Ed25519 public key (or account label)
    amount: int          # atomic units
    fee: int             # atomic units, paid to FEE_ACCOUNT
    nonce: int
    timestamp: int = 0
    data: Dict[str, Any] = field(default_factory=dict)
    signature: str = ""

    def header(self) -> Dict[str, Any]:
        return {"domain": DOMAIN_TX, "version": self.version, "network": self.network, "kind": self.kind,
                "sender": self.sender, "recipient": self.recipient, "amount": self.amount,
                "fee": self.fee, "nonce": self.nonce, "timestamp": self.timestamp, "data": self.data}

    @property
    def id(self) -> str:
        return hash_obj(self.header())

    def verify(self, network: Optional[str] = None) -> bool:
        try:
            if self.version != TX_VERSION or self.kind not in KINDS:
                return False
            if network is not None and self.network != network:
                return False
            if isinstance(self.amount, bool) or not isinstance(self.amount, int) or not 0 <= self.amount <= U128_MAX:
                return False
            if isinstance(self.fee, bool) or not isinstance(self.fee, int) or not 0 <= self.fee <= U128_MAX:
                return False
            if self.amount + self.fee > U128_MAX:
                return False
            if not isinstance(self.nonce, int) or self.nonce < 0:
                return False
            if len(str(self.data)) > MAX_DATA_BYTES * 4:
                return False
            if len(self.sender) != 64 or len(self.recipient) != 64:
                return False
            if self.sender == self.recipient and self.kind == "transfer" and self.fee == 0:
                return False
            return verify(bytes.fromhex(self.sender), bytes.fromhex(self.id), bytes.fromhex(self.signature))
        except (ValueError, TypeError):
            return False

    def to_dict(self) -> Dict[str, Any]:
        return {**self.header(), "id": self.id, "signature": self.signature}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Transaction":
        return cls(version=int(d["version"]), network=str(d["network"]), kind=str(d["kind"]),
                   sender=str(d["sender"]), recipient=str(d["recipient"]), amount=int(d["amount"]),
                   fee=int(d["fee"]), nonce=int(d["nonce"]), timestamp=int(d.get("timestamp", 0)),
                   data=dict(d.get("data", {})), signature=str(d.get("signature", "")))


def sign_transaction(secret: bytes, kind: str, recipient: str, amount: Amount, nonce: int, *,
                     fee: Amount = ZERO, network: str = DEFAULT_NETWORK, timestamp: int = 0,
                     data: Optional[Dict[str, Any]] = None, version: int = TX_VERSION) -> Transaction:
    if kind not in KINDS:
        raise TxError(f"unknown tx kind: {kind}")
    if len(recipient) != 64:
        raise TxError("recipient must be a 32-byte hex public key")
    if len(str(data or {})) > MAX_DATA_BYTES * 4:
        raise TxError("data too large")
    tx = Transaction(version=version, network=network, kind=kind, sender=public_key(secret).hex(),
                     recipient=recipient, amount=amount.atomic, fee=fee.atomic, nonce=nonce,
                     timestamp=timestamp, data=dict(data or {}))
    return Transaction(**{**tx.__dict__, "signature": sign(secret, bytes.fromhex(tx.id)).hex()})


def _leaf_bytes(addr: str, balance: int, nonce: int) -> bytes:
    return bytes.fromhex(addr) + balance.to_bytes(16, "big") + nonce.to_bytes(8, "big")


class AccountState:
    """Deterministic account balances + nonces with a Merkle state root."""

    def __init__(self, network: str = DEFAULT_NETWORK, operator: Optional[str] = None) -> None:
        self.network = network
        self.operator = operator        # hex key allowed to sign protocol "mint" txs
        self.accounts: Dict[str, Dict[str, int]] = {}

    # ---- reads --------------------------------------------------------
    def balance(self, addr: str) -> Amount:
        return Amount(self.accounts.get(addr, {}).get("balance", 0))

    def nonce(self, addr: str) -> int:
        return int(self.accounts.get(addr, {}).get("nonce", 0))

    def _leaves(self) -> Tuple[List[str], List[bytes]]:
        addrs = sorted(self.accounts.keys())
        return addrs, [_leaf_bytes(a, self.accounts[a]["balance"], self.accounts[a]["nonce"]) for a in addrs]

    def state_root(self) -> str:
        _addrs, leaves = self._leaves()
        return merkle.merkle_root(leaves)

    def account_proof(self, addr: str) -> Tuple[List[str], int]:
        addrs, leaves = self._leaves()
        if addr not in addrs:
            raise TxError("unknown account")
        i = addrs.index(addr)
        return merkle.inclusion_proof(leaves, i), i

    def verify_account(self, addr: str, proof: List[str], index: int, root: str) -> bool:
        acc = self.accounts.get(addr)
        if acc is None:
            return False
        addrs, _ = self._leaves()
        return merkle.verify_inclusion(_leaf_bytes(addr, acc["balance"], acc["nonce"]), proof, root, len(addrs), index)

    # ---- mutation -----------------------------------------------------
    def _touch(self, addr: str) -> Dict[str, int]:
        return self.accounts.setdefault(addr, {"balance": 0, "nonce": 0})

    def apply(self, tx: Transaction) -> None:
        """Validate and apply one transaction atomically; raises TxError with no state change."""
        if not tx.verify(self.network):
            raise TxError("invalid transaction (signature, version, network or encoding)")
        sender = self.accounts.get(tx.sender, {"balance": 0, "nonce": 0})
        if tx.nonce != sender["nonce"] + 1:
            raise TxError(f"bad nonce: expected {sender['nonce'] + 1}, got {tx.nonce}")
        if tx.kind == "mint":
            if not self.operator or tx.sender != self.operator:
                raise TxError("only the operator may sign protocol mint transactions")
        else:  # transfer
            if sender["balance"] < tx.amount + tx.fee:
                raise TxError("insufficient balance for amount + fee")
        # --- all checks passed: mutate ---
        if tx.kind == "transfer":
            s = self._touch(tx.sender)
            s["balance"] -= tx.amount + tx.fee
            s["nonce"] += 1
        else:
            self._touch(tx.sender)["nonce"] += 1
        if tx.amount:
            self._touch(tx.recipient)["balance"] += tx.amount
        if tx.fee:
            self._touch(FEE_ACCOUNT)["balance"] += tx.fee

    # ---- persistence --------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        return {"network": self.network, "operator": self.operator, "accounts": self.accounts}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "AccountState":
        st = cls(network=str(d.get("network", DEFAULT_NETWORK)), operator=d.get("operator"))
        st.accounts = {str(k): {"balance": int(v["balance"]), "nonce": int(v["nonce"])}
                       for k, v in d.get("accounts", {}).items()}
        return st


def replay(txs: List[Transaction], network: str = DEFAULT_NETWORK, operator: Optional[str] = None) -> AccountState:
    """Deterministic reconstruction of account state from an ordered transaction list."""
    st = AccountState(network=network, operator=operator)
    for tx in txs:
        st.apply(tx)
    return st

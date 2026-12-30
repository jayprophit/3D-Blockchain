"""Service contracts, capability discovery and the Agent Bridge adapter.

This is the *initial* ecosystem-integration seam (work package 8). It defines a
versioned, signed **service descriptor** that any ecosystem component (Agent
Bridge, Agent Bridge Comm, Hive Mind, Genesis, Aetherius ONE, Aetherius OS,
Ergynth, Financial AI System, AI Supply Chain, Passive Incomes, MAT) can
publish into the ledger's ``services`` namespace so others can discover it and
call it through an authenticated interface.

Also provides the shared execution adapter used by Agent Bridge:

    AgentBridgeAdapter.execute(task) -> signed ExecutionReceipt

The default ``LocalAgentBridgeAdapter`` is a deterministic local mock for tests
and demos. Production adapters must plug in the real Agent Bridge service.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .crypto import hash_obj, public_key, sign, verify
from .graph import BlockNode, Coordinate, Ledger

DOMAIN_SERVICE = "genesis3d.service.v1"
DOMAIN_EXEC = "genesis3d.execution.v1"


class ServiceError(ValueError):
    pass


@dataclass(frozen=True)
class ServiceContract:
    method: str
    input_schema: str      # hash of the JSON-schema/interface description
    output_schema: str

    def to_dict(self) -> Dict[str, str]:
        return {"method": self.method, "input": self.input_schema, "output": self.output_schema}


@dataclass(frozen=True)
class ServiceDescriptor:
    name: str
    version: str                       # semantic, e.g. "1.0.0"
    provider: str                      # hex Ed25519 public key of the owning service
    capabilities: Tuple[str, ...]
    endpoints: Dict[str, str]          # {"http": "...", "nostr": "...", "bridge": "..."}
    contracts: Tuple[ServiceContract, ...] = ()
    timestamp: int = 0
    signature: str = ""

    def header(self) -> Dict[str, Any]:
        return {"domain": DOMAIN_SERVICE, "kind": "service", "name": self.name, "version": self.version,
                "provider": self.provider, "capabilities": sorted(self.capabilities),
                "endpoints": dict(sorted(self.endpoints.items())),
                "contracts": [c.to_dict() for c in self.contracts], "timestamp": self.timestamp}

    @property
    def id(self) -> str:
        return hash_obj(self.header())

    def verify(self) -> bool:
        try:
            return verify(bytes.fromhex(self.provider), bytes.fromhex(self.id), bytes.fromhex(self.signature))
        except ValueError:
            return False

    def to_dict(self) -> Dict[str, Any]:
        return {**self.header(), "id": self.id, "signature": self.signature}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ServiceDescriptor":
        return cls(name=d["name"], version=d["version"], provider=d["provider"],
                   capabilities=tuple(d.get("capabilities", ())),
                   endpoints=dict(d.get("endpoints", {})),
                   contracts=tuple(ServiceContract(c["method"], c["input"], c["output"])
                                   for c in d.get("contracts", ())),
                   timestamp=int(d.get("timestamp", 0)), signature=d.get("signature", ""))


def make_service(secret: bytes, name: str, version: str, capabilities: Sequence[str],
                 endpoints: Dict[str, str], contracts: Sequence[Dict[str, str]] = (),
                 timestamp: int = 0) -> ServiceDescriptor:
    if not name or not version:
        raise ServiceError("name and version are required")
    if not capabilities:
        raise ServiceError("at least one capability is required")
    if not endpoints:
        raise ServiceError("at least one endpoint is required")
    for uri in endpoints.values():
        if not str(uri).split(":")[0] in ("http", "https", "wss", "ws", "nostr", "bridge", "genesis"):
            raise ServiceError(f"unsupported endpoint scheme: {uri}")
    d = ServiceDescriptor(name=name, version=version, provider=public_key(secret).hex(),
                          capabilities=tuple(sorted(set(capabilities))),
                          endpoints=dict(endpoints),
                          contracts=tuple(ServiceContract(c["method"], c["input"], c["output"])
                                          for c in contracts), timestamp=timestamp)
    return ServiceDescriptor(**{**d.__dict__, "signature": sign(secret, bytes.fromhex(d.id)).hex()})


def publish_service(ledger: Ledger, secret: bytes, descriptor: ServiceDescriptor, *,
                    timestamp: int = 0, namespace: str = "services") -> BlockNode:
    """Anchor a service descriptor in the ledger. Only the provider may publish it."""
    if not descriptor.verify():
        raise ServiceError("descriptor signature invalid")
    if descriptor.provider != public_key(secret).hex():
        raise ServiceError("only the provider may publish this service")
    node = BlockNode.create(
        Coordinate(ledger.next_x(), namespace, f"service:{descriptor.name}@{descriptor.version}"),
        kind="service", content_root=descriptor.id, timestamp=timestamp,
        payload=descriptor.to_dict(), secret=secret,
    )
    ledger.add(node)
    return node


def _semver_key(v: str) -> Tuple[int, ...]:
    try:
        parts = tuple(int(p) for p in v.split("."))
        return parts + (0,) * (3 - len(parts)) if len(parts) < 3 else parts
    except ValueError:
        return (0, 0, 0)


class ServiceRegistry:
    """In-memory view over service nodes; rebuildable from the ledger at any time."""

    def __init__(self) -> None:
        self.by_id: Dict[str, ServiceDescriptor] = {}
        self.node_of: Dict[str, str] = {}

    def register(self, descriptor: ServiceDescriptor, node_id: str = "") -> None:
        if not descriptor.verify():
            raise ServiceError("descriptor signature invalid")
        cur = self.by_id.get(descriptor.id)
        if cur is None:
            self.by_id[descriptor.id] = descriptor
            self.node_of[descriptor.id] = node_id

    def index_ledger(self, ledger: Ledger, namespace: str = "services") -> int:
        n = 0
        for node in ledger.namespace(namespace):
            if node.kind != "service":
                continue
            try:
                d = ServiceDescriptor.from_dict(node.payload)
            except (KeyError, TypeError):
                continue
            if d.verify():
                self.register(d, node.id)
                n += 1
        return n

    def services(self) -> List[ServiceDescriptor]:
        return sorted(self.by_id.values(), key=lambda d: (d.name, _semver_key(d.version), d.id))

    def get(self, name: str) -> Optional[ServiceDescriptor]:
        """Latest version of a named service."""
        matches = [d for d in self.by_id.values() if d.name == name]
        if not matches:
            return None
        return max(matches, key=lambda d: (_semver_key(d.version), d.timestamp, d.id))

    def find(self, capability: str) -> List[ServiceDescriptor]:
        return [d for d in self.services() if capability in d.capabilities]

    def has_contract(self, descriptor: ServiceDescriptor, method: str) -> bool:
        return any(c.method == method for c in descriptor.contracts)


# ---------------------------------------------------------------------------
# Agent Bridge adapter (shared execution)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ExecutionReceipt:
    task_id: str
    adapter: str
    provider: str
    ok: bool
    result: Any
    timestamp: int
    signature: str = ""

    def header(self) -> Dict[str, Any]:
        return {"domain": DOMAIN_EXEC, "kind": "execution-receipt", "task_id": self.task_id,
                "adapter": self.adapter, "provider": self.provider, "ok": self.ok,
                "result": self.result, "timestamp": self.timestamp}

    @property
    def id(self) -> str:
        return hash_obj(self.header())

    def verify(self) -> bool:
        try:
            return verify(bytes.fromhex(self.provider), bytes.fromhex(self.id), bytes.fromhex(self.signature))
        except ValueError:
            return False


class AgentBridgeAdapter(ABC):
    """Common execution interface. Real adapters call the Agent Bridge service."""

    name = "agent-bridge"

    @abstractmethod
    def execute(self, tool: str, args: Dict[str, Any]) -> Any: ...


class LocalAgentBridgeAdapter(AgentBridgeAdapter):
    """Deterministic in-process adapter used by tests and the local node.

    Supported tools (all pure): "echo", "sum", "hash". No external side effects.
    Execution receipts are signed with the operator's Ed25519 key.
    """

    def __init__(self, secret: bytes, timestamp: int = 0) -> None:
        self.secret = secret
        self.timestamp = timestamp

    def execute(self, tool: str, args: Dict[str, Any]) -> Any:
        if tool == "echo":
            return {"echo": args.get("value")}
        if tool == "sum":
            nums = args.get("numbers", [])
            if not isinstance(nums, list) or not all(isinstance(x, int) and not isinstance(x, bool) for x in nums):
                raise ServiceError("sum requires a list of integers")
            return {"sum": sum(nums)}
        if tool == "hash":
            return {"hash": hash_obj(args.get("value"))}
        raise ServiceError(f"unknown tool: {tool}")

    def receipt(self, task_id: str, tool: str, args: Dict[str, Any]) -> ExecutionReceipt:
        try:
            result = self.execute(tool, args)
            ok = True
        except ServiceError as e:
            result = {"error": str(e)}
            ok = False
        base = ExecutionReceipt(task_id=task_id, adapter=self.name, provider=public_key(self.secret).hex(),
                                ok=ok, result=result, timestamp=self.timestamp)
        return ExecutionReceipt(**{**base.__dict__, "signature": sign(self.secret, bytes.fromhex(base.id)).hex()})

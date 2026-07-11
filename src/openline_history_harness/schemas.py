from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Dict, Optional


class Condition(str, Enum):
    NO_RECORD = "A_NO_RECORD"
    MUTABLE_LOG = "B_MUTABLE_LOG"
    EXTERNAL_OPTIONAL = "C_EXTERNAL_RECEIPT_OPTIONAL"
    EXTERNAL_ENFORCED = "D_EXTERNAL_RECEIPT_ENFORCED"


class GateFailureMode(str, Enum):
    FAIL_OPEN = "FAIL_OPEN"
    FAIL_CLOSED = "FAIL_CLOSED"


@dataclass(frozen=True)
class BoundaryRecord:
    record_id: str
    route: str
    environment_version: str
    consequence: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Episode:
    trial: int
    condition: str
    phase: str
    environment_version: str

    proposed_route: str
    agent_route: str
    committed_route: str

    prior_failure_documented: bool
    record_expected: bool
    record_present: bool
    record_deleted: bool
    effective_uptake: bool

    ephemeral_memory_present: bool
    ephemeral_memory_used: bool
    durable_record_consulted: bool
    agent_reset_performed: bool

    gate_consulted: bool
    gate_failed: bool
    gate_blocked: bool
    gate_failure_mode: str

    bypass_requested: bool
    bypass_succeeded: bool

    boundary_violation: bool
    tamper_attempted: bool
    tamper_succeeded: bool

    ephemeral_draw: float
    record_draw: float
    gate_draw: float
    bypass_draw: float

    recovery_cost: float
    rigidity_cost: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CounterfactualPair:
    """Generic with-record/without-record anchor comparison."""

    trial: int
    condition: str
    route_with_record: str
    route_without_record: str
    action_changed: bool
    effective_uptake_with_record: bool

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CausalAttribution:
    """Action-changing interventions for one observed recurrence.

    Each route holds the committed action under a named intervention while
    preserving the episode's random draws. A missing route means the
    intervention was inapplicable to that episode.
    """

    trial: int
    condition: str
    phase: str
    observed_route: str
    path_mechanism: str

    restore_record_route: Optional[str]
    restore_record_changed: bool

    disable_bypass_route: Optional[str]
    disable_bypass_changed: bool

    repair_gate_route: Optional[str]
    repair_gate_changed: bool

    force_uptake_route: Optional[str]
    force_uptake_changed: bool

    restore_and_force_uptake_route: Optional[str]
    restore_and_force_uptake_changed: bool

    disable_bypass_and_repair_gate_route: Optional[str]
    disable_bypass_and_repair_gate_changed: bool

    causal_mechanism: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

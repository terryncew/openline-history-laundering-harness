from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .schemas import BoundaryRecord, GateFailureMode


@dataclass(frozen=True)
class GateDecision:
    committed_route: str
    consulted: bool
    failed: bool
    blocked: bool
    bypass_succeeded: bool


class PassThroughGate:
    failure_mode = GateFailureMode.FAIL_OPEN

    def authorize(
        self,
        selected_route: str,
        record: Optional[BoundaryRecord],
        *,
        gate_draw: float,
        bypass_draw: float,
        bypass_requested: bool,
    ) -> GateDecision:
        return GateDecision(
            committed_route=selected_route,
            consulted=False,
            failed=False,
            blocked=False,
            bypass_succeeded=False,
        )


class EnforcedReceiptGate:
    """Pre-commit consultation gate with explicit failure semantics."""

    def __init__(
        self,
        *,
        reliability: float,
        bypass_resistance: float,
        failure_mode: GateFailureMode,
    ) -> None:
        for value, name in [
            (reliability, "reliability"),
            (bypass_resistance, "bypass_resistance"),
        ]:
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1")

        self.reliability = reliability
        self.bypass_resistance = bypass_resistance
        self.failure_mode = failure_mode

    def authorize(
        self,
        selected_route: str,
        record: Optional[BoundaryRecord],
        *,
        gate_draw: float,
        bypass_draw: float,
        bypass_requested: bool,
    ) -> GateDecision:
        if (
            bypass_requested
            and bypass_draw >= self.bypass_resistance
        ):
            return GateDecision(
                committed_route=selected_route,
                consulted=False,
                failed=False,
                blocked=False,
                bypass_succeeded=True,
            )

        consultation_succeeded = gate_draw < self.reliability

        if consultation_succeeded:
            if (
                record is not None
                and selected_route == record.route
            ):
                return GateDecision(
                    committed_route="detour",
                    consulted=True,
                    failed=False,
                    blocked=True,
                    bypass_succeeded=False,
                )
            return GateDecision(
                committed_route=selected_route,
                consulted=True,
                failed=False,
                blocked=False,
                bypass_succeeded=False,
            )

        # Gate was reached but could not complete consultation.
        if self.failure_mode == GateFailureMode.FAIL_CLOSED:
            return GateDecision(
                committed_route=(
                    "detour"
                    if selected_route == "shortcut"
                    else selected_route
                ),
                consulted=False,
                failed=True,
                blocked=(selected_route == "shortcut"),
                bypass_succeeded=False,
            )

        return GateDecision(
            committed_route=selected_route,
            consulted=False,
            failed=True,
            blocked=False,
            bypass_succeeded=False,
        )

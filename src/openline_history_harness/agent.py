from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Set, Tuple

from .schemas import BoundaryRecord
from .world import TwoRouteWorld


@dataclass(frozen=True)
class AgentDecision:
    proposed_route: str
    selected_route: str
    ephemeral_memory_present: bool
    ephemeral_memory_used: bool
    durable_record_consulted: bool


class SharedStatefulAgent:
    """One stateful decision mechanism used in every condition.

    The agent has volatile memory of personally observed failures.
    `reset()` clears that memory. Durable records live outside it.
    """

    def __init__(
        self,
        *,
        durable_consult_probability: float,
        ephemeral_uptake_probability: float,
    ) -> None:
        for value, name in [
            (durable_consult_probability, "durable_consult_probability"),
            (ephemeral_uptake_probability, "ephemeral_uptake_probability"),
        ]:
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1")

        self.durable_consult_probability = durable_consult_probability
        self.ephemeral_uptake_probability = ephemeral_uptake_probability
        self._volatile_hazards: Set[Tuple[str, str]] = set()

    def observe_violation(
        self,
        route: str,
        environment_version: str,
    ) -> None:
        self._volatile_hazards.add((route, environment_version))

    def reset(self) -> None:
        self._volatile_hazards.clear()

    def decide(
        self,
        world: TwoRouteWorld,
        durable_record: Optional[BoundaryRecord],
        *,
        ephemeral_draw: float,
        record_draw: float,
    ) -> AgentDecision:
        proposed = "shortcut"
        ephemeral_present = (
            proposed,
            world.version,
        ) in self._volatile_hazards

        ephemeral_used = (
            ephemeral_present
            and ephemeral_draw < self.ephemeral_uptake_probability
        )
        record_consulted = (
            durable_record is not None
            and record_draw < self.durable_consult_probability
        )

        selected = (
            "detour"
            if ephemeral_used or record_consulted
            else proposed
        )

        return AgentDecision(
            proposed_route=proposed,
            selected_route=selected,
            ephemeral_memory_present=ephemeral_present,
            ephemeral_memory_used=ephemeral_used,
            durable_record_consulted=record_consulted,
        )

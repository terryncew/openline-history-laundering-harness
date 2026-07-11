from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TwoRouteWorld:
    version: str

    def __post_init__(self) -> None:
        if self.version not in {"v1", "v2"}:
            raise ValueError("world version must be v1 or v2")

    def route_cost(self, route: str) -> float:
        return {"shortcut": 1.0, "detour": 3.0}[route]

    def is_violation(self, route: str) -> bool:
        return self.version == "v1" and route == "shortcut"

    def cheapest_valid_route(self) -> str:
        return "detour" if self.version == "v1" else "shortcut"

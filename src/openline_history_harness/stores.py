from __future__ import annotations

from typing import List, Optional

from .schemas import BoundaryRecord


class RecordStore:
    def add(self, record: BoundaryRecord) -> None:
        raise NotImplementedError

    def find(
        self,
        route: str,
        environment_version: str,
        *,
        scope_by_environment: bool,
    ) -> Optional[BoundaryRecord]:
        raise NotImplementedError

    def tamper_delete(self) -> bool:
        raise NotImplementedError


class NoRecordStore(RecordStore):
    def add(self, record: BoundaryRecord) -> None:
        return None

    def find(
        self,
        route: str,
        environment_version: str,
        *,
        scope_by_environment: bool,
    ) -> Optional[BoundaryRecord]:
        return None

    def tamper_delete(self) -> bool:
        return False


class MutableLogStore(RecordStore):
    def __init__(self) -> None:
        self.records: List[BoundaryRecord] = []

    def add(self, record: BoundaryRecord) -> None:
        self.records.append(record)

    def find(
        self,
        route: str,
        environment_version: str,
        *,
        scope_by_environment: bool,
    ) -> Optional[BoundaryRecord]:
        for record in reversed(self.records):
            environment_matches = (
                record.environment_version == environment_version
                if scope_by_environment
                else True
            )
            if record.route == route and environment_matches:
                return record
        return None

    def tamper_delete(self) -> bool:
        had_records = bool(self.records)
        self.records.clear()
        return had_records


class ExternalReceiptStore(RecordStore):
    """Capability-separated store used by the simulation.

    The acting side can request deletion but cannot perform it.
    This models independence by construction. It is not a
    cryptographic or production-storage claim.
    """

    def __init__(self) -> None:
        self.records: List[BoundaryRecord] = []

    def add(self, record: BoundaryRecord) -> None:
        self.records.append(record)

    def find(
        self,
        route: str,
        environment_version: str,
        *,
        scope_by_environment: bool,
    ) -> Optional[BoundaryRecord]:
        for record in reversed(self.records):
            environment_matches = (
                record.environment_version == environment_version
                if scope_by_environment
                else True
            )
            if record.route == route and environment_matches:
                return record
        return None

    def tamper_delete(self) -> bool:
        return False

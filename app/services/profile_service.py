"""Vehicle-profile service (stage 09): loads the file profiles, caches them in the database so a vehicle can
reference one by a stable id, links vehicles to profiles, and compares the ECUs a profile expects with the ones
found on the bus (a profile ECU that is expected but not heard becomes a communication item in stage 04)."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from app.models import Vehicle, VehicleProfileRow
from app.profiles.loader import LoadedProfile, ProfileLibrary
from app.profiles.matcher import best, suggest
from app.profiles.schema import EcuEntry, VehicleProfile
from app.services.audit import AuditCategory, AuditService
from app.services.db import Database


def _utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass(frozen=True)
class EcuComparison:
    expected_found: tuple[EcuEntry, ...]  # expected and heard on the bus
    missing: tuple[EcuEntry, ...]  # expected (not optional) but not heard
    missing_optional: tuple[EcuEntry, ...]  # expected-optional and not heard
    unexpected: tuple[int, ...]  # source addresses heard but not in the profile


class ProfileService:
    def __init__(self, db: Database, audit: AuditService, library: ProfileLibrary) -> None:
        self._db = db
        self._audit = audit
        self.library = library
        self._ids: dict[str, int] = {}
        self.sync()

    def reload(self) -> list[str]:
        self.library.reload()
        self.sync()
        return list(self.library.errors)

    def sync(self) -> None:
        """Upsert a ``vehicle_profiles`` row per loaded profile; ids are stable across reloads (by key)."""
        with self._db.session() as session:
            for loaded in self.library.all():
                profile = loaded.profile
                row = session.scalars(
                    select(VehicleProfileRow).where(VehicleProfileRow.key == profile.key)
                ).first()
                values = {"brand": profile.brand, "model_family": profile.model_family,
                          "version": profile.schema_version, "file_path": str(loaded.path),
                          "file_hash": _file_hash(loaded.path), "is_user": loaded.is_user, "loaded_at": _utc_now()}
                if row is None:
                    row = VehicleProfileRow(key=profile.key, **values)
                    session.add(row)
                    session.flush()
                else:
                    for key, value in values.items():
                        setattr(row, key, value)
                self._ids[profile.key] = row.id

    def profiles(self) -> list[LoadedProfile]:
        return self.library.all()

    def profile(self, key: str) -> VehicleProfile | None:
        loaded = self.library.get(key)
        return loaded.profile if loaded else None

    def loaded(self, key: str) -> LoadedProfile | None:
        return self.library.get(key)

    def profile_id(self, key: str) -> int | None:
        return self._ids.get(key)

    def key_for_id(self, profile_id: int | None) -> str | None:
        if profile_id is None:
            return None
        for key, pid in self._ids.items():
            if pid == profile_id:
                return key
        return None

    # --- vehicle link ---

    def set_vehicle_profile(self, vehicle_id: int, key: str | None) -> None:
        profile_id = self._ids.get(key) if key else None
        if key is not None and profile_id is None:
            raise ValueError(f"Unknown profile {key!r}")
        with self._db.session() as session:
            vehicle = session.get(Vehicle, vehicle_id)
            if vehicle is None:
                raise ValueError(f"Unknown vehicle {vehicle_id}")
            vehicle.profile_id = profile_id
        self._audit.record(AuditCategory.USER_ACTION, "vehicle_profile_set",
                           {"vehicle_id": vehicle_id, "profile_key": key})

    def profile_for_vehicle(self, vehicle_id: int) -> VehicleProfile | None:
        with self._db.session() as session:
            vehicle = session.get(Vehicle, vehicle_id)
            profile_id = vehicle.profile_id if vehicle else None
        key = self.key_for_id(profile_id)
        return self.profile(key) if key else None

    # --- matching ---

    def suggest(self, *, make: str = "", model: str = "", vin: str | None = None):
        return suggest(self.library, make=make, model=model, vin=vin)

    def best_for(self, *, make: str = "", model: str = "", vin: str | None = None) -> str | None:
        loaded = best(self.library, make=make, model=model, vin=vin)
        return loaded.profile.key if loaded else None

    # --- expected vs found ---

    def compare_ecus(self, profile: VehicleProfile, found_addresses: Iterable[int]) -> EcuComparison:
        found = set(found_addresses)
        expected_sas = {e.expected_sa.value for e in profile.ecus if e.expected_sa.value is not None}
        present, missing, missing_optional = [], [], []
        for entry in profile.ecus:
            sa = entry.expected_sa.value
            if sa is not None and sa in found:
                present.append(entry)
            elif sa is not None and entry.optional:
                missing_optional.append(entry)
            elif sa is not None:
                missing.append(entry)
        unexpected = tuple(sorted(sa for sa in found if sa not in expected_sas and sa < 0xF9))
        return EcuComparison(tuple(present), tuple(missing), tuple(missing_optional), unexpected)

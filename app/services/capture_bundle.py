""""Capture for developer" (stage 07): one zip with what is needed to analyse a problem offline — the latest raw
CAN log, the application logs, the ECU list, live values, recent audit entries and version information.

Privacy: the VIN is replaced by "VIN-REDACTED" in the ECU list unless the user explicitly keeps it. The raw CAN
log itself is copied as recorded (it can contain the VIN if the truck broadcast it); the README says so.
"""

from __future__ import annotations

import json
import platform
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app import __version__
from app.core.paths import log_dir
from app.models import CanLog
from app.services.audit import AuditCategory, AuditService
from app.services.connection import ConnectionManager

AUDIT_ENTRIES = 500
VIN_REDACTED = "VIN-REDACTED"
README = """TruckDiag Pro capture bundle
============================
Created to help analyse a problem offline. Contents:
- app_info.json   application, Python and OS versions; connection and adapter details
- ecus.json       ECUs seen on the bus (NAME, DM1/DM2, identification){vin_note}
- live.json       latest live values
- audit.json      the last {audit} audit-log entries
- logs/           application log files
- can_log.blf     the latest raw CAN log (as recorded — it may contain the VIN if the truck sent it)
"""


def _redact(identification: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    result = {kind: dict(fields) for kind, fields in identification.items()}
    if "vehicle_id" in result:
        result["vehicle_id"] = {key: VIN_REDACTED for key in result["vehicle_id"]}
    return result


def _ecus(manager: ConnectionManager, keep_vin: bool) -> list[dict[str, Any]]:
    discovery = manager.discovery
    if discovery is None:
        return []
    ecus = []
    for ecu in discovery.snapshot():
        identification = ecu.identification if keep_vin else _redact(ecu.identification)
        ecus.append({
            "source_address": ecu.source_address,
            "name": ecu.name.hex if ecu.name else None,
            "frames": ecu.frames,
            "identification": identification,
            "dm1": [[d.spn, d.fmi, d.oc, d.cm] for d in ecu.dm1.dtcs] if ecu.dm1 else None,
            "dm2": [[d.spn, d.fmi, d.oc, d.cm] for d in ecu.dm2.dtcs] if ecu.dm2 else None,
        })
    return ecus


def _live(manager: ConnectionManager) -> list[dict[str, Any]]:
    live = manager.live
    if live is None:
        return []
    return [{"signal": s.definition.key, "spn": s.definition.spn, "source_address": s.source_address,
             "value": s.value, "unit": s.definition.unit, "status": s.status.value, "age_s": s.age_s}
            for s in live.store.snapshot(include_missing=False)]


def _app_info(manager: ConnectionManager) -> dict[str, Any]:
    info = manager.info
    interface = manager.interface
    connection = None
    if info is not None:
        caps = interface.capabilities if interface is not None else None
        connection = {
            "interface": info.interface_key, "name": info.interface_name, "device": info.device,
            "bitrate": info.bitrate, "channel": info.channel, "simulation": info.is_simulation,
            "hardware_listen_only": caps.supports_listen_only if caps else None,
            "bus_state": interface.bus_state().value if interface is not None else None,
        }
    return {
        "app_version": __version__,
        "python": sys.version,
        "platform": platform.platform(),
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "transmit_level": manager.guard.level.value,
        "connection": connection,
        "adapters": [{"backend": s.backend, "usable": s.usable, "reason": s.reason.value if s.reason else None,
                      "detail": s.detail, "devices": [d.device for d in s.devices]}
                     for s in manager.detector.all()],
    }


def latest_can_log(manager: ConnectionManager) -> Path | None:
    with manager.db.session() as session:
        row = session.scalars(select(CanLog).order_by(CanLog.id.desc())).first()
        path = Path(row.file_path) if row else None
    return path if path is not None and path.exists() else None


def build_capture_bundle(
    path: Path, manager: ConnectionManager, data_dir: Path, audit: AuditService, keep_vin: bool = False
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    entries = [{"ts": e.ts.isoformat(), "category": e.category.value, "action": e.action, "details": e.details}
               for e in audit.recent(AUDIT_ENTRIES)]
    if not keep_vin:
        for entry in entries:
            fields = entry["details"].get("fields")
            if entry["details"].get("kind") == "vehicle_id" and isinstance(fields, dict):
                entry["details"] = {**entry["details"], "fields": {k: VIN_REDACTED for k in fields}}
    can_log = latest_can_log(manager)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        vin_note = "" if keep_vin else " — VIN replaced by VIN-REDACTED"
        bundle.writestr("README.txt", README.format(vin_note=vin_note, audit=AUDIT_ENTRIES))
        bundle.writestr("app_info.json", json.dumps(_app_info(manager), indent=1, ensure_ascii=False))
        bundle.writestr("ecus.json", json.dumps(_ecus(manager, keep_vin), indent=1, ensure_ascii=False))
        bundle.writestr("live.json", json.dumps(_live(manager), indent=1, ensure_ascii=False))
        bundle.writestr("audit.json", json.dumps(entries, indent=1, ensure_ascii=False, default=str))
        for log_file in sorted(log_dir(data_dir).glob("*.log*")):
            bundle.write(log_file, f"logs/{log_file.name}")
        if can_log is not None:
            bundle.write(can_log, "can_log.blf")
    audit.record(AuditCategory.USER_ACTION, "capture_bundle_saved",
                 {"file": str(path), "vin_kept": keep_vin, "can_log": str(can_log) if can_log else None})
    return path

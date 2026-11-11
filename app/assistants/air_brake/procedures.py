"""Air/brake procedure kinds (stage 11).

The evaluated procedures (build-up, leak-down, brake-chamber stroke) are handled by ``timers`` and ``records``;
the observational ones (compressor cut-in/out, air-dryer purge, reservoir tracking) are recorded with their
pressures and notes. This module just names the kinds and the small shared helpers.
"""

from __future__ import annotations

from enum import StrEnum


class ProcedureType(StrEnum):
    BUILD_UP = "build_up"
    LEAK_DOWN_RELEASED = "leak_down_released"
    LEAK_DOWN_APPLIED = "leak_down_applied"
    COMPRESSOR = "compressor"
    AIR_DRYER = "air_dryer"
    RESERVOIR = "reservoir"
    WHEEL_RECORDS = "wheel_records"


#: Which leak-down variant uses which limits block.
LEAK_DOWN_VARIANTS = {
    ProcedureType.LEAK_DOWN_RELEASED: "service_released",
    ProcedureType.LEAK_DOWN_APPLIED: "service_applied",
}

RECORDED = "recorded"  # result for observational procedures (not pass/fail)

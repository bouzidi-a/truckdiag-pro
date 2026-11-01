"""Simulated air-production / air-pressure management ECU (stage 05).

The address 0x30 is a **simulator choice** and requires OEM verification: which address (and which ECU) handles
air production differs between vehicle makers. It is deliberately not added to the preferred-address table.
"""

from app.protocols.j1939.constants import INDUSTRY_GROUP_ON_HIGHWAY
from app.protocols.j1939.name import J1939Name
from app.simulation.ecus.base import SimulatedEcuConfig

AIR_ADDRESS = 0x30
AIR_ADDRESS_SOURCE = "Simulator choice — requires OEM verification"
FUNCTION_AIR_PLACEHOLDER = 129  # industry-group-specific range: simulator placeholder


def air_config() -> SimulatedEcuConfig:
    return SimulatedEcuConfig(
        key="air",
        source_address=AIR_ADDRESS,
        name=J1939Name(identity_number=0x0E0030, manufacturer_code=0, function=FUNCTION_AIR_PLACEHOLDER,
                       industry_group=INDUSTRY_GROUP_ON_HIGHWAY),
    )

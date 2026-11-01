"""Simulated body controller at source address 0x21 (J1939 preferred address "Body Controller", stage 05)."""

from app.protocols.j1939.constants import INDUSTRY_GROUP_ON_HIGHWAY
from app.protocols.j1939.name import J1939Name
from app.simulation.ecus.base import SimulatedEcuConfig

BODY_ADDRESS = 0x21
BODY_ADDRESS_SOURCE = "SAE J1939 base document, preferred address 33 (0x21) Body Controller"
# NAME function in the industry-group-specific range: a simulator placeholder, not a real product value.
FUNCTION_BODY_PLACEHOLDER = 128


def body_config() -> SimulatedEcuConfig:
    return SimulatedEcuConfig(
        key="body",
        source_address=BODY_ADDRESS,
        name=J1939Name(identity_number=0x0E0021, manufacturer_code=0, function=FUNCTION_BODY_PLACEHOLDER,
                       industry_group=INDUSTRY_GROUP_ON_HIGHWAY),
    )

"""Simulated brakes/EBS ECU at source address 0x0B (J1939 preferred address "Brakes - System Controller")."""

from app.protocols.j1939.constants import INDUSTRY_GROUP_ON_HIGHWAY
from app.protocols.j1939.name import J1939Name
from app.simulation.ecus.base import SimulatedDtc, SimulatedEcuConfig

EBS_ADDRESS = 0x0B
FUNCTION_BRAKES_SYSTEM_CONTROLLER = 9  # J1939 base document, NAME function 9 = Brakes - System Controller


def ebs_config() -> SimulatedEcuConfig:
    """No active DTC (DM1 "no DTC" frame), one previously active DTC."""
    return SimulatedEcuConfig(
        key="ebs",
        source_address=EBS_ADDRESS,
        name=J1939Name(
            identity_number=0x0E000B,
            manufacturer_code=0,  # simulator placeholder, not a real manufacturer
            function=FUNCTION_BRAKES_SYSTEM_CONTROLLER,
            industry_group=INDUSTRY_GROUP_ON_HIGHWAY,
        ),
        dm1=[],
        dm2=[SimulatedDtc(spn=789, fmi=5, oc=1)],
        component_id="SIM*EBS-SIM-1*B00000B*1*",
        software_ids=("SIM-EBS-SW-3.0",),
        ecu_id="SIM-EBS-PN-1*B00000B*CHASSIS*BRAKES*TRUCKDIAG SIMULATOR*",
    )

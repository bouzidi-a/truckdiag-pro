"""Simulated transmission ECU at source address 0x03 (J1939 preferred address "Transmission #1")."""

from app.protocols.j1939.constants import INDUSTRY_GROUP_ON_HIGHWAY
from app.protocols.j1939.name import J1939Name
from app.simulation.ecus.base import SimulatedDtc, SimulatedEcuConfig

TRANSMISSION_ADDRESS = 0x03
FUNCTION_TRANSMISSION = 3  # J1939 base document, NAME function 3 = Transmission (industry-group independent)


def transmission_config() -> SimulatedEcuConfig:
    """Two active DTCs: one normal, one in legacy format (CM = 1) with occurrence count not available (127)."""
    return SimulatedEcuConfig(
        key="transmission",
        source_address=TRANSMISSION_ADDRESS,
        name=J1939Name(
            identity_number=0x0E0003,
            manufacturer_code=0,  # simulator placeholder, not a real manufacturer
            function=FUNCTION_TRANSMISSION,
            industry_group=INDUSTRY_GROUP_ON_HIGHWAY,
        ),
        dm1=[SimulatedDtc(spn=177, fmi=0, oc=2), SimulatedDtc(spn=523, fmi=9, oc=127, cm=1)],
        dm1_lamps=(0x04, 0xFF),  # amber warning lamp on
        dm2=[],
        component_id="SIM*GEARBOX-SIM-1*T000003*1*",
        software_ids=("SIM-TCU-SW-2.1",),
        ecu_id="SIM-TCU-PN-1*T000003*GEARBOX*TRANSMISSION*TRUCKDIAG SIMULATOR*",
    )

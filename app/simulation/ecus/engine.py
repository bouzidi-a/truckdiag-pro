"""Simulated engine ECU at source address 0x00 (J1939 preferred address "Engine #1")."""

from app.protocols.j1939.constants import INDUSTRY_GROUP_ON_HIGHWAY
from app.protocols.j1939.name import J1939Name
from app.simulation.ecus.base import SimulatedDtc, SimulatedEcuConfig

ENGINE_ADDRESS = 0x00
FUNCTION_ENGINE = 0  # J1939 base document, NAME function 0 = Engine (industry-group independent)


def engine_config() -> SimulatedEcuConfig:
    """Two active DTCs (so DM1 needs a BAM transfer), amber warning lamp on, one previously active DTC."""
    return SimulatedEcuConfig(
        key="engine",
        source_address=ENGINE_ADDRESS,
        name=J1939Name(
            identity_number=0x0E0001,
            manufacturer_code=0,  # simulator placeholder, not a real manufacturer
            function=FUNCTION_ENGINE,
            industry_group=INDUSTRY_GROUP_ON_HIGHWAY,
        ),
        dm1=[SimulatedDtc(spn=110, fmi=0, oc=3), SimulatedDtc(spn=100, fmi=1, oc=1)],
        dm1_lamps=(0x04, 0xFF),  # amber warning lamp on (bits 4-3 = 01), no flashing
        dm2=[SimulatedDtc(spn=636, fmi=2, oc=5)],
        component_id="SIM*ENGINE-SIM-1*E000001*1*",
        software_ids=("SIM-ENG-SW-1.0",),
        ecu_id="SIM-ENG-PN-1*E000001*ENGINE BAY*ENGINE*TRUCKDIAG SIMULATOR*",
        vin="TDSIM000000000001",
    )

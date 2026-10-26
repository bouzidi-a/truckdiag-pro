"""Simulated J1939 ECUs (stage 02): engine, transmission and brakes/EBS. Simulator only — fictional data."""

from app.simulation.ecus.base import SimulatedDtc, SimulatedEcu, SimulatedEcuConfig
from app.simulation.ecus.ebs import ebs_config
from app.simulation.ecus.engine import engine_config
from app.simulation.ecus.transmission import transmission_config


def default_ecu_configs() -> tuple[SimulatedEcuConfig, ...]:
    return (engine_config(), transmission_config(), ebs_config())


__all__ = [
    "SimulatedDtc",
    "SimulatedEcu",
    "SimulatedEcuConfig",
    "default_ecu_configs",
    "ebs_config",
    "engine_config",
    "transmission_config",
]

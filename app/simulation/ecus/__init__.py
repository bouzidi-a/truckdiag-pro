"""Simulated J1939 ECUs (stage 02): engine, transmission and brakes/EBS. Simulator only — fictional data."""

from app.simulation.ecus.base import SimulatedDtc, SimulatedEcu, SimulatedEcuConfig
from app.simulation.ecus.ebs import ebs_config
from app.simulation.ecus.engine import engine_config
from app.simulation.ecus.transmission import transmission_config


from app.simulation.ecus.air import air_config  # noqa: E402
from app.simulation.ecus.body import body_config  # noqa: E402


def default_ecu_configs() -> tuple[SimulatedEcuConfig, ...]:
    return (engine_config(), transmission_config(), ebs_config())


__all__ = [
    "air_config",
    "body_config",
    "SimulatedDtc",
    "SimulatedEcu",
    "SimulatedEcuConfig",
    "default_ecu_configs",
    "ebs_config",
    "engine_config",
    "transmission_config",
]

"""Roborock: the robot vacuum, through the unofficial `python-roborock` library (V1)."""

from themi_home.connectors.roborock.client import (
    BadCode,
    LoginExpired,
    RoborockAccount,
    RoborockError,
    RoborockLogin,
    RoborockSession,
    RobotOffline,
    VacuumDevice,
)
from themi_home.connectors.roborock.events import (
    VacuumStatus,
)
from themi_home.connectors.roborock.watch import PROVIDER, RoborockWatcher

__all__ = [
    "PROVIDER",
    "BadCode",
    "LoginExpired",
    "RoborockAccount",
    "RoborockError",
    "RoborockLogin",
    "RoborockSession",
    "RoborockWatcher",
    "RobotOffline",
    "VacuumDevice",
    "VacuumStatus",
]

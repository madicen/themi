"""CatGenie: the litter box, through the CatGenie app's cloud (PetNovations) (CG1a)."""

from themi_home.connectors.catgenie.client import (
    BadCode,
    CatGenieAccount,
    CatGenieClient,
    CatGenieConfig,
    CatGenieError,
    SignInLost,
)
from themi_home.connectors.catgenie.events import (
    CLEANS,
    LOW,
    OUT,
    LitterBoxReading,
)
from themi_home.connectors.catgenie.watch import (
    CatGenieWatcher,
)

__all__ = [
    "CLEANS",
    "LOW",
    "OUT",
    "BadCode",
    "CatGenieAccount",
    "CatGenieClient",
    "CatGenieConfig",
    "CatGenieError",
    "CatGenieWatcher",
    "LitterBoxReading",
    "SignInLost",
]

from typing import Any

from backend.game.installation_catalog import InstallationCatalog
from backend.game.technology_catalog import TechnologyCatalog


def public_game_state(
    player: dict[str, Any],
    installations: InstallationCatalog,
    technologies: TechnologyCatalog,
) -> dict[str, Any]:
    return technologies.apply_to_state(player, installations.state_for_player(player))

from dataclasses import dataclass

from backend.game.installation_catalog import InstallationCatalog
from backend.game.technology_catalog import TechnologyCatalog
from backend.services.account_service import AccountService
from backend.services.game_service import GameService
from backend.storage.database import Database


@dataclass(frozen=True)
class ClickerApplication:
    accounts: AccountService
    game: GameService
    installations: InstallationCatalog
    technologies: TechnologyCatalog

    @classmethod
    def create(
        cls,
        database: Database,
        installations: InstallationCatalog,
        technologies: TechnologyCatalog,
    ) -> ClickerApplication:
        accounts = AccountService(database, installations, technologies)
        return cls(
            accounts,
            GameService(database, installations, technologies),
            installations,
            technologies,
        )

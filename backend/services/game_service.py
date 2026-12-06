"""Server-authoritative mission actions and asteroid technology recovery."""

from __future__ import annotations

import re
import secrets
import time
from typing import Any
from http import HTTPStatus

from backend.game.installation_catalog import InstallationCatalog
from backend.game.technology_catalog import TechnologyCatalog
from backend.services.authentication import player_for_session
from backend.services.public_game_state import public_game_state
from backend.services.service_error import ServiceError
from backend.services.settings import MAX_INTERVENTIONS_PER_SECOND, OFFLINE_CAP_SECONDS
from backend.storage.database import Database
from backend.storage.player_unit_of_work import PlayerUnitOfWork
from backend.services.authenticated_player import AuthenticatedPlayer


class GameService:
    def __init__(
        self,
        database: Database,
        installations: InstallationCatalog,
        technologies: TechnologyCatalog,
        *,
        clock=time.time,
    ):
        self._database = database
        self._installations = installations
        self._technologies = technologies
        self._clock = clock

    def state(self, token: str | None) -> AuthenticatedPlayer:
        now = self._clock()
        with self._database.transaction() as unit:
            player = player_for_session(unit, token, now)
        state = public_game_state(player, self._installations, self._technologies)
        elapsed = min(OFFLINE_CAP_SECONDS, max(0, now - player["last_update"]))
        accrued = state["energyPerSecond"] * elapsed
        state["credits"] += accrued
        state["totalEnergySupplied"] += accrued
        return AuthenticatedPlayer(player["username"], state)

    def details(self, token: str | None) -> dict[str, Any]:
        result = self.state(token)
        state = result.state
        owned = state["installations"]
        technologies = state["technologies"]
        contributions = self._technologies.contribution_breakdown(owned, technologies)

        installations = []
        for index, installation in enumerate(self._installations.items):
            installation_id = installation["id"]
            installations.append({
                "id": installation_id,
                "name": installation["name"],
                "detail": installation["detail"],
                "image": installation["image"],
                "deployedCount": owned[installation_id],
                "unlocked": self._installations.is_unlocked(installation_id, owned),
                "discovered": (
                    index == 0
                    or self._installations.is_unlocked(
                        self._installations.items[index - 1]["id"], owned
                    )
                ),
                "baseCreditCost": installation["baseCreditCost"],
                "nextCreditCost": self._installations.credit_cost(
                    installation, owned[installation_id]
                ),
                "energyPerSecondPerUnit": installation["energyPerSecond"],
                "energyPerInterventionPerUnit": installation["energyPerIntervention"],
                "energyPerSecondContribution": contributions[
                    "energyPerSecondByInstallation"
                ][installation_id],
                "energyPerInterventionContribution": contributions[
                    "energyPerInterventionByInstallation"
                ][installation_id],
                "unlockAfterPrevious": installation.get("unlockAfterPrevious", 10),
                "previousInstallationName": (
                    self._installations.items[index - 1]["name"] if index else None
                ),
            })

        technology_details = []
        for technology in self._technologies.items:
            bonus = contributions["technologyBonuses"][technology["id"]]
            detail = self._technologies.public_item_for(technology["id"], owned)
            detail["discovered"] = technology["id"] in technologies
            if detail["detailable"]:
                detail["energyPerSecondBonus"] = bonus["energyPerSecond"]
                detail["energyPerInterventionBonus"] = bonus["energyPerIntervention"]
            technology_details.append(detail)

        return {
            "username": result.username,
            "state": state,
            "installations": installations,
            "technologies": technology_details,
        }

    def configuration(self, token: str | None) -> dict[str, Any]:
        result = self.state(token)
        return {
            "installations": self._installations.items,
            "technologies": self._technologies.public_items_for(
                result.state["installations"]
            ),
            "unlockedInstallations": result.state["unlockedInstallations"],
            "asteroid": {
                "spawnIntervalSeconds": {
                    "min": self._technologies.spawn_interval[0],
                    "max": self._technologies.spawn_interval[1],
                },
                "flightDurationSeconds": self._technologies.flight_duration,
            },
        }

    def action(self, token: str | None, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        now = self._clock()
        with self._database.transaction(immediate=True) as unit:
            player = player_for_session(unit, token, now)
            player = self._settle(unit, player, now)
            owned = self._installations.normalize_installations(player["installations_json"])

            if action == "intervene":
                self._intervene(unit, player, now)
            elif action == "deploy":
                self._deploy(unit, player, owned, payload)
            elif action == "reset":
                unit.reset_player(
                    player["id"],
                    now,
                    now + self._technologies.next_spawn_delay(),
                )
            else:
                raise ServiceError(HTTPStatus.NOT_FOUND, "Action inconnue.")

            updated = unit.player_by_id(player["id"])
        if updated is None:
            raise RuntimeError("Player disappeared after a game action.")
        return public_game_state(updated, self._installations, self._technologies)

    def asteroid(self, token: str | None) -> dict[str, Any]:
        now = self._clock()
        with self._database.transaction(immediate=True) as unit:
            player = player_for_session(unit, token, now)
            owned_technologies = self._technologies.normalize_technologies(
                player["technologies_json"]
            )
            if len(owned_technologies) == len(self._technologies.items):
                return {"asteroid": None, "complete": True}

            asteroid_id = player["asteroid_id"]
            expires_at = player["asteroid_expires_at"]
            if asteroid_id and expires_at is not None and expires_at > now:
                return {
                    "asteroid": {
                        "id": asteroid_id,
                        "startedAt": player["asteroid_started_at"],
                        "expiresAt": expires_at,
                    },
                    "complete": False,
                }

            if asteroid_id:
                unit.update_asteroid(
                    player["id"],
                    None,
                    None,
                    None,
                    player["asteroid_ready_at"],
                )
                return {"asteroid": None, "complete": False}

            ready_at = player["asteroid_ready_at"]
            if ready_at is None:
                unit.update_asteroid(
                    player["id"],
                    None,
                    None,
                    None,
                    now + self._technologies.next_spawn_delay(),
                )
                return {"asteroid": None, "complete": False}
            if ready_at > now:
                return {"asteroid": None, "complete": False}

            asteroid_id = secrets.token_hex(16)
            expires_at = now + self._technologies.flight_duration
            unit.update_asteroid(
                player["id"],
                asteroid_id,
                now,
                expires_at,
                now + self._technologies.next_spawn_delay(),
            )
            return {
                "asteroid": {
                    "id": asteroid_id,
                    "startedAt": now,
                    "expiresAt": expires_at,
                },
                "complete": False,
            }

    def recover_technology(self, token: str | None, asteroid_id: Any) -> dict[str, Any]:
        if not isinstance(asteroid_id, str) or not re.fullmatch(r"[a-f0-9]{32}", asteroid_id):
            raise ServiceError(HTTPStatus.BAD_REQUEST, "Astéroïde invalide.")

        now = self._clock()
        with self._database.transaction(immediate=True) as unit:
            player = player_for_session(unit, token, now)
            if (
                player["asteroid_id"] != asteroid_id
                or player["asteroid_expires_at"] is None
                or player["asteroid_expires_at"] <= now
            ):
                raise ServiceError(HTTPStatus.CONFLICT, "Cet astéroïde n’est plus disponible.")

            owned_technologies = self._technologies.normalize_technologies(
                player["technologies_json"]
            )
            available = [
                technology for technology in self._technologies.items
                if technology["id"] not in owned_technologies
            ]
            if not available:
                raise ServiceError(
                    HTTPStatus.CONFLICT,
                    "Toutes les technologies ont déjà été récupérées.",
                )

            player = self._settle(unit, player, now)
            technology = secrets.choice(available)
            owned_technologies.append(technology["id"])
            unit.save_technology(
                player["id"],
                owned_technologies,
                player["asteroid_ready_at"] or now + self._technologies.next_spawn_delay(),
            )
            updated = unit.player_by_id(player["id"])

        if updated is None:
            raise RuntimeError("Player disappeared after claiming an asteroid.")
        owned_installations = self._installations.normalize_installations(
            updated["installations_json"]
        )
        public_technology = self._technologies.public_item_for(
            technology["id"], owned_installations
        )
        return {
            "state": public_game_state(updated, self._installations, self._technologies),
            "technology": public_technology,
        }

    def _settle(
        self, unit: PlayerUnitOfWork, player: dict[str, Any], now: float
    ) -> dict[str, Any]:
        elapsed = min(OFFLINE_CAP_SECONDS, max(0, now - player["last_update"]))
        bonus = (
            public_game_state(player, self._installations, self._technologies)[
                "energyPerSecond"
            ]
            * elapsed
        )
        return unit.settle_player(player["id"], bonus, now)

    def _intervene(
        self,
        unit: PlayerUnitOfWork,
        player: dict[str, Any],
        now: float,
    ) -> None:
        bucket = int(now)
        interventions_in_bucket = (
            player["interventions_in_bucket"]
            if player["intervention_bucket"] == bucket
            else 0
        )
        if interventions_in_bucket >= MAX_INTERVENTIONS_PER_SECOND:
            raise ServiceError(
                HTTPStatus.TOO_MANY_REQUESTS,
                "Trop d’interventions. Réessaie dans un instant.",
            )
        gain = public_game_state(
            player, self._installations, self._technologies
        )["energyPerIntervention"]
        unit.record_intervention(
            player["id"],
            player["credits"] + gain,
            gain,
            bucket,
            interventions_in_bucket + 1,
        )

    def _deploy(
        self,
        unit: PlayerUnitOfWork,
        player: dict[str, Any],
        owned: dict[str, int],
        payload: dict[str, Any],
    ) -> None:
        installation_id = payload.get("installationId")
        installation = (
            self._installations.by_id.get(installation_id)
            if isinstance(installation_id, str)
            else None
        )
        if installation is None:
            raise ServiceError(HTTPStatus.BAD_REQUEST, "Installation inconnue.")
        if not self._installations.is_unlocked(installation_id, owned):
            raise ServiceError(HTTPStatus.FORBIDDEN, "Cette installation est encore verrouillée.")
        cost = self._installations.credit_cost(installation, owned[installation_id])
        if player["credits"] < cost:
            raise ServiceError(HTTPStatus.CONFLICT, "Tu n’as pas assez de crédits de contrat.")
        owned[installation_id] += 1
        unit.save_deployment(player["id"], player["credits"] - cost, owned)

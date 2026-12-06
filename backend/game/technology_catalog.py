"""Validation and effects for the technology catalog."""

from __future__ import annotations

import json
import math
import re
import secrets
from pathlib import Path
from typing import Any

from backend.game.installation_catalog import InstallationCatalog
from backend.game.invalid_technology_configuration import InvalidTechnologyConfiguration


_TECHNOLOGY_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_TECHNOLOGY_IMAGE = re.compile(
    r"^/client/assets/technologies/[a-z0-9][a-z0-9-]*\.svg$"
)


class TechnologyCatalog:
    def __init__(self, config: dict[str, Any], installations: InstallationCatalog):
        if not isinstance(config, dict):
            raise InvalidTechnologyConfiguration("Technology configuration must be an object.")
        asteroid = config.get("asteroid")
        if not isinstance(asteroid, dict):
            raise InvalidTechnologyConfiguration("Technology configuration needs asteroid settings.")
        interval = asteroid.get("spawnIntervalSeconds")
        if not isinstance(interval, dict):
            raise InvalidTechnologyConfiguration("Asteroid spawn interval must be an object.")
        minimum = interval.get("min")
        maximum = interval.get("max")
        if (
            isinstance(minimum, bool)
            or not isinstance(minimum, int)
            or isinstance(maximum, bool)
            or not isinstance(maximum, int)
            or minimum < 1
            or maximum < minimum
        ):
            raise InvalidTechnologyConfiguration("Asteroid spawn interval is invalid.")
        flight = asteroid.get("flightDurationSeconds")
        if (
            isinstance(flight, bool)
            or not isinstance(flight, (int, float))
            or not math.isfinite(flight)
            or flight < 5
        ):
            raise InvalidTechnologyConfiguration("Asteroid flight must last at least five seconds.")

        technologies = config.get("technologies")
        if not isinstance(technologies, list) or not technologies:
            raise InvalidTechnologyConfiguration("Technology catalog must be a non-empty list.")
        seen_ids: set[str] = set()
        for index, technology in enumerate(technologies):
            self._validate_technology(technology, index, seen_ids, installations)

        self._items = tuple(technologies)
        self._by_id = {technology["id"]: technology for technology in self._items}
        self._installations = installations
        self._interval = (minimum, maximum)
        self._flight = float(flight)

    @classmethod
    def from_file(cls, path: Path, installations: InstallationCatalog) -> TechnologyCatalog:
        try:
            config = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise InvalidTechnologyConfiguration(
                f"Unable to read technology catalog: {error}"
            ) from error
        return cls(config, installations)

    @staticmethod
    def _validate_technology(
        technology: Any,
        index: int,
        seen_ids: set[str],
        installations: InstallationCatalog,
    ) -> None:
        if not isinstance(technology, dict):
            raise InvalidTechnologyConfiguration(
                f"Technology at position {index} must be an object."
            )
        technology_id = technology.get("id")
        if not isinstance(technology_id, str) or not _TECHNOLOGY_ID.fullmatch(technology_id):
            raise InvalidTechnologyConfiguration(
                f"Technology at position {index} has an invalid id."
            )
        if technology_id in seen_ids:
            raise InvalidTechnologyConfiguration(f"Duplicate technology id: {technology_id}.")
        seen_ids.add(technology_id)

        for field in ("name", "description"):
            if not isinstance(technology.get(field), str) or not technology[field].strip():
                raise InvalidTechnologyConfiguration(
                    f"Technology {technology_id} needs a non-empty {field}."
                )
        image = technology.get("image")
        if not isinstance(image, str) or not _TECHNOLOGY_IMAGE.fullmatch(image):
            raise InvalidTechnologyConfiguration(
                f"Technology {technology_id} needs a valid image path."
            )
        reveal_installation_id = technology.get("revealInstallationId")
        if (
            not isinstance(reveal_installation_id, str)
            or reveal_installation_id not in installations.by_id
        ):
            raise InvalidTechnologyConfiguration(
                f"Technology {technology_id} needs a valid reveal installation."
            )

        effect = technology.get("effect")
        if not isinstance(effect, dict):
            raise InvalidTechnologyConfiguration(f"Technology {technology_id} needs an effect.")
        effect_type = effect.get("type")
        if effect_type == "energy_bonus_per_installation":
            installation_id = effect.get("installationId")
            fraction = effect.get("fraction")
            if (
                not isinstance(installation_id, str)
                or installation_id not in installations.by_id
                or isinstance(fraction, bool)
                or not isinstance(fraction, (int, float))
                or not math.isfinite(fraction)
                or not 0 < fraction <= 1
            ):
                raise InvalidTechnologyConfiguration(
                    f"Technology {technology_id} has an invalid effect."
                )
        elif effect_type == "intervention_energy_bonus_per_installation":
            excluded_id = effect.get("excludeInstallationId")
            amount = effect.get("amount")
            if (
                not isinstance(excluded_id, str)
                or excluded_id not in installations.by_id
                or isinstance(amount, bool)
                or not isinstance(amount, (int, float))
                or not math.isfinite(amount)
                or amount <= 0
            ):
                raise InvalidTechnologyConfiguration(
                    f"Technology {technology_id} has an invalid effect."
                )
        else:
            raise InvalidTechnologyConfiguration(
                f"Technology {technology_id} has an unknown effect."
            )

    @property
    def items(self) -> tuple[dict[str, Any], ...]:
        return self._items

    def public_item_for(
        self,
        technology_id: str,
        owned_installations: dict[str, int],
    ) -> dict[str, Any]:
        item = self._by_id[technology_id]
        detailable = self._installations.is_unlocked(
            item["revealInstallationId"], owned_installations
        )
        if not detailable:
            return {"id": technology_id, "detailable": False}
        return {
            "id": technology_id,
            "detailable": True,
            "name": item["name"],
            "description": item["description"],
            "image": item["image"],
        }

    def public_items_for(self, owned_installations: dict[str, int]) -> list[dict[str, Any]]:
        return [
            self.public_item_for(item["id"], owned_installations)
            for item in self._items
        ]

    @property
    def spawn_interval(self) -> tuple[int, int]:
        return self._interval

    @property
    def flight_duration(self) -> float:
        return self._flight

    def next_spawn_delay(self) -> int:
        minimum, maximum = self._interval
        return minimum + secrets.randbelow(maximum - minimum + 1)

    def normalize_technologies(self, stored: str | list[Any]) -> list[str]:
        try:
            raw = json.loads(stored) if isinstance(stored, str) else stored
        except json.JSONDecodeError as error:
            raise ValueError("Stored technology list is invalid JSON.") from error
        if not isinstance(raw, list):
            raise ValueError("Stored technologies must be a list.")
        if any(
            not isinstance(technology_id, str) or technology_id not in self._by_id
            for technology_id in raw
        ):
            raise ValueError("Stored technology id is invalid.")
        if len(set(raw)) != len(raw):
            raise ValueError("Stored technology list contains duplicates.")
        return raw

    def apply_to_state(self, player: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
        technologies = self.normalize_technologies(player["technologies_json"])
        contributions = self.contribution_breakdown(state["installations"], technologies)
        state["energyPerSecond"] = sum(contributions["energyPerSecondByInstallation"].values())
        state["energyPerIntervention"] = 1 + sum(
            contributions["energyPerInterventionByInstallation"].values()
        )
        state["technologies"] = technologies
        return state

    def contribution_breakdown(
        self,
        owned_installations: dict[str, int],
        owned_technologies: list[str],
    ) -> dict[str, Any]:
        energy_per_second_by_installation = {
            installation["id"]: installation["energyPerSecond"]
            * owned_installations[installation["id"]]
            for installation in self._installations.items
        }
        energy_per_intervention_by_installation = {
            installation["id"]: installation["energyPerIntervention"]
            * owned_installations[installation["id"]]
            for installation in self._installations.items
        }
        technology_bonuses = {
            technology["id"]: {"energyPerSecond": 0.0, "energyPerIntervention": 0.0}
            for technology in self._items
        }

        for technology_id in owned_technologies:
            effect = self._by_id[technology_id]["effect"]
            if effect["type"] == "energy_bonus_per_installation":
                installation_id = effect["installationId"]
                base_energy = (
                    self._installations.by_id[installation_id]["energyPerSecond"]
                    * owned_installations[installation_id]
                )
                bonus = base_energy * effect["fraction"]
                energy_per_second_by_installation[installation_id] += bonus
                technology_bonuses[technology_id]["energyPerSecond"] += bonus
            elif effect["type"] == "intervention_energy_bonus_per_installation":
                for installation_id, amount in owned_installations.items():
                    if installation_id != effect["excludeInstallationId"]:
                        bonus = amount * effect["amount"]
                        energy_per_intervention_by_installation[installation_id] += bonus
                        technology_bonuses[technology_id]["energyPerIntervention"] += bonus

        return {
            "energyPerSecondByInstallation": energy_per_second_by_installation,
            "energyPerInterventionByInstallation": energy_per_intervention_by_installation,
            "technologyBonuses": technology_bonuses,
        }

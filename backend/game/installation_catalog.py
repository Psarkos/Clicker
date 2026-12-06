"""Validation and rules for the installation catalog."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from backend.game.invalid_installation_configuration import InvalidInstallationConfiguration


_INSTALLATION_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_INSTALLATION_IMAGE = re.compile(
    r"^/client/assets/installations/[a-z0-9][a-z0-9-]*\.svg$"
)


class InstallationCatalog:
    def __init__(self, installations: list[dict[str, Any]]):
        if not isinstance(installations, list) or not installations:
            raise InvalidInstallationConfiguration("Installation catalog must be a non-empty list.")
        seen_ids: set[str] = set()
        for index, installation in enumerate(installations):
            self._validate_installation(installation, index, seen_ids)
        self._installations = tuple(installations)
        self._by_id = {installation["id"]: installation for installation in self._installations}

    @classmethod
    def from_file(cls, path: Path) -> InstallationCatalog:
        try:
            config = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise InvalidInstallationConfiguration(
                f"Unable to read installation catalog: {error}"
            ) from error
        return cls(config)

    @staticmethod
    def _validate_installation(installation: Any, index: int, seen_ids: set[str]) -> None:
        if not isinstance(installation, dict):
            raise InvalidInstallationConfiguration(
                f"Installation at position {index} must be an object."
            )
        installation_id = installation.get("id")
        if not isinstance(installation_id, str) or not _INSTALLATION_ID.fullmatch(installation_id):
            raise InvalidInstallationConfiguration(
                f"Installation at position {index} has an invalid id."
            )
        if installation_id in seen_ids:
            raise InvalidInstallationConfiguration(f"Duplicate installation id: {installation_id}.")
        seen_ids.add(installation_id)

        for field in ("name", "detail"):
            if not isinstance(installation.get(field), str) or not installation[field].strip():
                raise InvalidInstallationConfiguration(
                    f"Installation {installation_id} needs a non-empty {field}."
                )
        image = installation.get("image")
        if not isinstance(image, str) or not _INSTALLATION_IMAGE.fullmatch(image):
            raise InvalidInstallationConfiguration(
                f"Installation {installation_id} needs a valid image path."
            )
        for field, minimum in (
            ("baseCreditCost", 0),
            ("energyPerIntervention", 0),
            ("energyPerSecond", 0),
        ):
            value = installation.get(field)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value < minimum
                or (field == "baseCreditCost" and value == 0)
            ):
                raise InvalidInstallationConfiguration(
                    f"Installation {installation_id} has an invalid {field}."
                )

        required = installation.get("unlockAfterPrevious", 10)
        if isinstance(required, bool) or not isinstance(required, int) or required < 1:
            raise InvalidInstallationConfiguration(
                f"Installation {installation_id} has an invalid unlock requirement."
            )

    @property
    def items(self) -> tuple[dict[str, Any], ...]:
        return self._installations

    @property
    def by_id(self) -> dict[str, dict[str, Any]]:
        return self._by_id

    def normalize_installations(self, stored: str | dict[str, Any]) -> dict[str, int]:
        try:
            raw = json.loads(stored) if isinstance(stored, str) else stored
        except json.JSONDecodeError as error:
            raise ValueError("Stored installation counts are invalid JSON.") from error
        if not isinstance(raw, dict):
            raise ValueError("Stored installation counts must be an object.")

        owned: dict[str, int] = {}
        for installation in self._installations:
            amount = raw.get(installation["id"], 0)
            if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
                raise ValueError(f"Stored installation count is invalid: {installation['id']}.")
            owned[installation["id"]] = amount
        return owned

    def energy_per_second(self, owned: dict[str, int]) -> float:
        return sum(
            installation["energyPerSecond"] * owned[installation["id"]]
            for installation in self._installations
        )

    def energy_per_intervention(self, owned: dict[str, int]) -> float:
        return 1 + sum(
            installation["energyPerIntervention"] * owned[installation["id"]]
            for installation in self._installations
        )

    @staticmethod
    def credit_cost(installation: dict[str, Any], owned_count: int) -> int:
        return math.floor(installation["baseCreditCost"] * 1.17**owned_count)

    def is_unlocked(self, installation_id: str, owned: dict[str, int]) -> bool:
        index = next(
            (
                index
                for index, installation in enumerate(self._installations)
                if installation["id"] == installation_id
            ),
            None,
        )
        if index is None:
            return False
        if index == 0:
            return True
        installation = self._installations[index]
        required = installation.get("unlockAfterPrevious", 10)
        previous_id = self._installations[index - 1]["id"]
        return owned[previous_id] >= required

    def state_for_player(self, player: dict[str, Any]) -> dict[str, Any]:
        owned = self.normalize_installations(player["installations_json"])
        return {
            "credits": player["credits"],
            "totalEnergySupplied": player["total_energy_supplied"],
            "interventions": player["interventions"],
            "installations": owned,
            "energyPerSecond": self.energy_per_second(owned),
            "energyPerIntervention": self.energy_per_intervention(owned),
            "unlockedInstallations": [
                installation["id"]
                for installation in self._installations
                if self.is_unlocked(installation["id"], owned)
            ],
            "revision": player["revision"],
        }

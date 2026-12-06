import json
import tempfile
import unittest
from pathlib import Path

from backend.game.installation_catalog import InstallationCatalog
from backend.game.invalid_installation_configuration import InvalidInstallationConfiguration
from backend.game.invalid_technology_configuration import InvalidTechnologyConfiguration
from backend.game.technology_catalog import TechnologyCatalog
from backend.settings import ROOT


class InstallationCatalogTests(unittest.TestCase):
    def setUp(self):
        self.installations = InstallationCatalog.from_file(
            ROOT / "config" / "installations.json"
        )
        self.technologies = TechnologyCatalog.from_file(
            ROOT / "config" / "technologies.json",
            self.installations,
        )

    def test_unlocks_follow_previous_installation_count(self):
        owned = {item["id"]: 0 for item in self.installations.items}
        owned["field_crew"] = 9

        self.assertTrue(self.installations.is_unlocked("field_crew", owned))
        self.assertFalse(self.installations.is_unlocked("plasma_injectors", owned))

        owned["field_crew"] = 10
        self.assertTrue(self.installations.is_unlocked("plasma_injectors", owned))
        self.assertFalse(self.installations.is_unlocked("revival_drones", owned))

    def test_late_installations_unlock_after_previous_deployments(self):
        owned = {item["id"]: 0 for item in self.installations.items}
        owned["support_colonies"] = 9
        self.assertFalse(self.installations.is_unlocked("dyson_sphere", owned))

        owned["support_colonies"] = 10
        self.assertTrue(self.installations.is_unlocked("dyson_sphere", owned))
        self.assertFalse(self.installations.is_unlocked("pulsar_network", owned))

        owned["dyson_sphere"] = 10
        self.assertTrue(self.installations.is_unlocked("pulsar_network", owned))

    def test_duplicate_ids_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "installations.json"
            path.write_text(
                json.dumps([self.installations.items[0], self.installations.items[0]]),
                encoding="utf-8",
            )

            with self.assertRaises(InvalidInstallationConfiguration):
                InstallationCatalog.from_file(path)

    def test_non_finite_installation_values_are_rejected(self):
        invalid_installation = dict(self.installations.items[0], baseCreditCost=float("nan"))
        with self.assertRaises(InvalidInstallationConfiguration):
            InstallationCatalog([invalid_installation])

    def test_installations_require_local_svg_image_assets(self):
        invalid_installation = dict(self.installations.items[0], image="https://example.com/image.svg")
        with self.assertRaises(InvalidInstallationConfiguration):
            InstallationCatalog([invalid_installation])

    def test_invalid_persisted_installation_counts_are_not_silently_accepted(self):
        with self.assertRaises(ValueError):
            self.installations.normalize_installations({"field_crew": -1})

    def test_technologies_boost_target_energy_and_intervention_energy(self):
        owned = {item["id"]: 0 for item in self.installations.items}
        owned.update({
            "field_crew": 5,
            "plasma_injectors": 2,
            "stellar_collectors": 4,
        })
        player = {
            "installations_json": json.dumps(owned),
            "technologies_json": json.dumps(["focusing_lens", "conversion_gloves"]),
            "credits": 0,
            "total_energy_supplied": 0,
            "interventions": 0,
            "revision": 0,
        }

        state = self.technologies.apply_to_state(
            player, self.installations.state_for_player(player)
        )

        self.assertEqual(state["energyPerSecond"], 127)
        self.assertEqual(state["energyPerIntervention"], 12)
        self.assertEqual(state["technologies"], ["focusing_lens", "conversion_gloves"])

    def test_new_technologies_boost_their_target_installations(self):
        owned = {item["id"]: 0 for item in self.installations.items}
        owned.update({
            "field_crew": 5,
            "plasma_injectors": 2,
            "revival_drones": 3,
            "support_colonies": 1,
            "dyson_sphere": 2,
            "black_hole_extractor": 1,
        })
        technology_ids = [
            "lunar_trajectory_chart",
            "drone_reactor",
            "colony_core",
            "pulsar_relay",
            "dark_matter_converter",
        ]
        player = {
            "installations_json": json.dumps(owned),
            "technologies_json": json.dumps(technology_ids),
            "credits": 0,
            "total_energy_supplied": 0,
            "interventions": 0,
            "revision": 0,
        }

        state = self.technologies.apply_to_state(
            player, self.installations.state_for_player(player)
        )

        self.assertEqual(state["energyPerSecond"], 378146.25)
        self.assertEqual(state["energyPerIntervention"], 24)
        self.assertEqual(state["technologies"], technology_ids)

    def test_invalid_technology_effects_are_rejected(self):
        config = json.loads(
            (ROOT / "config" / "technologies.json").read_text(encoding="utf-8")
        )
        config["technologies"][0]["effect"]["installationId"] = "missing-installation"

        with self.assertRaises(InvalidTechnologyConfiguration):
            TechnologyCatalog(config, self.installations)

    def test_technologies_require_local_svg_image_assets(self):
        config = json.loads(
            (ROOT / "config" / "technologies.json").read_text(encoding="utf-8")
        )
        config["technologies"][0]["image"] = "https://example.com/image.svg"

        with self.assertRaises(InvalidTechnologyConfiguration):
            TechnologyCatalog(config, self.installations)

    def test_technologies_require_a_valid_reveal_installation(self):
        config = json.loads(
            (ROOT / "config" / "technologies.json").read_text(encoding="utf-8")
        )
        config["technologies"][0]["revealInstallationId"] = "missing-installation"

        with self.assertRaises(InvalidTechnologyConfiguration):
            TechnologyCatalog(config, self.installations)

    def test_asteroid_flight_cannot_be_configured_under_five_seconds(self):
        config = json.loads(
            (ROOT / "config" / "technologies.json").read_text(encoding="utf-8")
        )
        config["asteroid"]["flightDurationSeconds"] = 4

        with self.assertRaises(InvalidTechnologyConfiguration):
            TechnologyCatalog(config, self.installations)


if __name__ == "__main__":
    unittest.main()

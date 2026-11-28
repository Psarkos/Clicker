import http.cookiejar
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener
from unittest.mock import patch

import server


class ClickerAPITests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Path(self.temp_dir.name) / "test.sqlite3"
        self.database_patch = patch.object(server, "DATABASE", self.database)
        self.database_patch.start()
        server.initialize_database()
        self.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.ClickerHandler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.httpd.server_port}"
        self.opener = self.new_opener()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join()
        self.database_patch.stop()
        self.temp_dir.cleanup()

    @staticmethod
    def new_opener():
        return build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def request(self, path, payload=None, opener=None):
        body = json.dumps(payload or {}).encode()
        request = Request(
            self.origin + path,
            data=body,
            headers={"Content-Type": "application/json", "Origin": self.origin},
        )
        try:
            response = (opener or self.opener).open(request)
        except HTTPError as error:
            response = error
        with response:
            return response.code, json.loads(response.read())

    def get(self, path, opener=None):
        request = Request(self.origin + path, headers={"Origin": self.origin})
        try:
            response = (opener or self.opener).open(request)
        except HTTPError as error:
            response = error
        with response:
            return response.code, json.loads(response.read())

    def register(self, username, opener=None):
        return self.request(
            "/api/register",
            {"username": username, "password": "secure-test-password"},
            opener,
        )

    def test_client_cannot_grant_dust_with_click_payload(self):
        status, _ = self.register("Alice")
        self.assertEqual(status, 200)

        status, result = self.request("/api/click", {"dust": 1_000_000_000})

        self.assertEqual(status, 200)
        self.assertEqual(result["state"]["dust"], 1)
        self.assertEqual(result["state"]["lifetime"], 1)
        self.assertEqual(result["state"]["clicks"], 1)

    def test_locked_upgrade_is_rejected_even_when_player_has_enough_dust(self):
        self.register("Alice")
        with server.connect_database() as connection:
            connection.execute("UPDATE players SET dust = 1000 WHERE username = 'Alice'")

        status, result = self.request("/api/buy", {"upgradeId": "garden"})

        self.assertEqual(status, 403)
        self.assertIn("verrouillée", result["error"])
        state_status, state = self.get("/api/state")
        self.assertEqual(state_status, 200)
        self.assertEqual(state["state"]["owned"]["garden"], 0)
        self.assertEqual(state["state"]["dust"], 1000)

    def test_progress_is_isolated_between_accounts(self):
        self.register("Alice")
        self.request("/api/click")
        second_opener = self.new_opener()
        status, bob = self.register("Bobby", second_opener)

        self.assertEqual(status, 200)
        self.assertEqual(bob["state"]["dust"], 0)
        status, alice = self.get("/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(alice["state"]["dust"], 1)

    def test_progress_survives_logout_and_login(self):
        self.register("Alice")
        self.request("/api/click")
        self.request("/api/logout")
        second_opener = self.new_opener()

        status, result = self.request(
            "/api/login",
            {"username": "alice", "password": "secure-test-password"},
            second_opener,
        )

        self.assertEqual(status, 200)
        self.assertEqual(result["state"]["dust"], 1)

    def test_clicks_are_rate_limited_by_server(self):
        self.register("Alice")
        fixed_now = time.time()
        with patch.object(server.time, "time", return_value=fixed_now):
            for _ in range(server.MAX_CLICKS_PER_SECOND):
                status, _ = self.request("/api/click")
                self.assertEqual(status, 200)
            status, result = self.request("/api/click")

        self.assertEqual(status, 429)
        self.assertIn("Trop de clics", result["error"])

    def test_failed_logins_are_rate_limited(self):
        fixed_now = time.time()
        with patch.object(server.time, "time", return_value=fixed_now):
            with patch.object(server, "PASSWORD_ITERATIONS", 1):
                self.assertEqual(self.register("Alice")[0], 200)
                for _ in range(19):
                    status, _ = self.request(
                        "/api/login",
                        {"username": "Alice", "password": "incorrect-password"},
                    )
                    self.assertEqual(status, 401)
                status, result = self.request(
                    "/api/login",
                    {"username": "Alice", "password": "incorrect-password"},
                )

        self.assertEqual(status, 429)
        self.assertIn("tentatives", result["error"])

    def test_server_accepts_purchase_when_unlocked_and_affordable(self):
        self.register("Alice")
        with server.connect_database() as connection:
            connection.execute(
                "UPDATE players SET dust = 100, owned_json = ? WHERE username = 'Alice'",
                (json.dumps({"gloves": 10, "garden": 0, "drone": 0, "observatory": 0}),),
            )

        status, result = self.request("/api/buy", {"upgradeId": "garden"})

        self.assertEqual(status, 200)
        self.assertEqual(result["state"]["owned"]["garden"], 1)
        self.assertEqual(result["state"]["dust"], 50)
        self.assertEqual(result["state"]["rate"], 1)


if __name__ == "__main__":
    unittest.main()

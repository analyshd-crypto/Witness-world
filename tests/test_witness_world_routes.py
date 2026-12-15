import importlib
import os
import sys
import tempfile
import unittest


class WitnessWorldRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="witness-world-routes-")
        os.environ["TRION_DB_PATH"] = os.path.join(cls.temp_dir.name, "routes.sqlite3")
        from fastapi.testclient import TestClient

        database_module = importlib.import_module("backend.database")
        importlib.reload(database_module)
        app_module = importlib.import_module("backend.main")
        importlib.reload(app_module)
        cls.app_module = app_module
        cls.database_module = database_module
        if os.path.abspath(database_module.DB_PATH) != os.path.abspath(os.environ["TRION_DB_PATH"]):
            raise RuntimeError("Witness World route tests must use their isolated temporary database.")
        cls.client = TestClient(app_module.app)
        cls.client.__enter__()

    @classmethod
    def origin_headers(cls):
        return {"Origin": "http://testserver"}

    def write_headers(self):
        return {
            "Origin": "http://testserver",
            "X-CSRF-Token": self.client.cookies.get("trion_csrf", ""),
        }

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.temp_dir.cleanup()

    def auth_setup(self):
        register = self.client.post(
            "/api/auth/register",
            json={"username": "routetest", "password": "A strong password 2040"},
            headers=self.origin_headers(),
        )
        self.assertEqual(register.status_code, 201, register.text)
        with self.app_module.db() as connection:
            connection.execute(
                "UPDATE users SET email=?, email_verified_at=? WHERE username=?",
                ("routetest@example.test", self.app_module.utc_now(), "routetest"),
            )
        login = self.client.post(
            "/api/auth/login",
            json={"username": "routetest", "password": "A strong password 2040"},
            headers=self.origin_headers(),
        )
        self.assertEqual(login.status_code, 200, login.text)
        return self.write_headers()

    def test_public_routes(self):
        directory = self.client.get("/api/beo/directory")
        self.assertEqual(directory.status_code, 200, directory.text)
        self.assertIsInstance(directory.json(), list)

        feed = self.client.get("/api/feed")
        self.assertEqual(feed.status_code, 200, feed.text)
        self.assertIsInstance(feed.json(), list)

        love = self.client.get("/api/love")
        self.assertEqual(love.status_code, 200, love.text)
        love_data = love.json()
        self.assertIn("policy", love_data)

        falsifiability = self.client.get("/api/falsifiability")
        self.assertEqual(falsifiability.status_code, 200, falsifiability.text)
        checks = falsifiability.json()["checks"]
        self.assertEqual(len(checks), 15)
        self.assertEqual([row["code"] for row in checks], [f"F{i}" for i in range(1, 16)])
        self.assertTrue(all(row["status"] == "NO_DATA" for row in checks))

        governance = self.client.get("/api/governance")
        self.assertEqual(governance.status_code, 200, governance.text)
        governance_data = governance.json()
        self.assertTrue(governance_data["demo_mode"])
        self.assertIn("initialization", governance_data)
        self.assertIn("anti_weaponization", governance_data)
        self.assertIn("gratitude", governance_data)

        status = self.client.get("/api/akashic/status")
        self.assertEqual(status.status_code, 200, status.text)
        self.assertIn("entries", status.json())

        verify = self.client.get("/api/akashic/verify")
        self.assertEqual(verify.status_code, 200, verify.text)
        self.assertTrue(verify.json()["valid"])

        entries = self.client.get("/api/akashic/entries")
        self.assertEqual(entries.status_code, 200, entries.text)
        self.assertIsInstance(entries.json(), list)

    def test_action_and_invest_routes(self):
        write_headers = self.auth_setup()

        creation = self.client.post(
            "/api/creations",
            json={
                "title": "Route test creation",
                "creator": "routetest",
                "domain": "Water",
                "entity_kind": "Person",
                "summary": "A creation used to obtain a BEO for route testing.",
                "tags": ["route-test"],
                "public": True,
            },
            headers=write_headers,
        )
        self.assertEqual(creation.status_code, 201, creation.text)
        beo_id = creation.json()["beo_id"]

        action = self.client.post(
            "/api/actions",
            json={
                "beo_id": beo_id,
                "action_type": "observe",
                "title": "Route test action",
                "detail": "A route action detail.",
                "is_public": True,
            },
            headers=write_headers,
        )
        self.assertEqual(action.status_code, 201, action.text)
        self.assertEqual(action.json()["action_type"], "observe")

        feed = self.client.get("/api/feed?limit=20")
        self.assertEqual(feed.status_code, 200, feed.text)
        titles = [item.get("title") for item in feed.json()]
        self.assertIn("Route test action", titles)

        profile = self.client.get(f"/api/beo/{beo_id}")
        self.assertEqual(profile.status_code, 200, profile.text)
        self.assertEqual(profile.json()["beo_id"], beo_id)
        self.assertIn("funding_eligibility", profile.json())
        self.assertIn("automatic_policy", profile.json())
        self.assertFalse(profile.json()["automatic_policy"]["execution_enabled"])
        self.assertIn("grow", profile.json())
        self.assertIn("entropy", profile.json()["grow"])
        self.assertIn("negative_space", profile.json()["grow"])
        self.assertIn("brt_phase", profile.json()["grow"])

        connections = self.client.get(f"/api/beo/{beo_id}/connections?limit=5")
        self.assertEqual(connections.status_code, 200, connections.text)
        self.assertIsInstance(connections.json(), list)
        filtered_connections = self.client.get(f"/api/beo/{beo_id}/connections?limit=5&domain=Water")
        self.assertEqual(filtered_connections.status_code, 200, filtered_connections.text)
        self.assertIsInstance(filtered_connections.json(), list)
        invalid_connections = self.client.get(f"/api/beo/{beo_id}/connections?archetype=NotAnArchetype")
        self.assertEqual(invalid_connections.status_code, 422, invalid_connections.text)

        eligibility = self.client.get(f"/api/beo/{beo_id}/eligibility")
        self.assertEqual(eligibility.status_code, 200, eligibility.text)
        self.assertIn("eligibility", eligibility.json())
        self.assertFalse(eligibility.json()["execution_enabled"])

        filtered_feed = self.client.get("/api/feed?min_coherence=0&entity_kind=Person")
        self.assertEqual(filtered_feed.status_code, 200, filtered_feed.text)
        self.assertIn("Route test action", [item["title"] for item in filtered_feed.json()])
        invalid_feed = self.client.get("/api/feed?archetype=NotAnArchetype")
        self.assertEqual(invalid_feed.status_code, 422, invalid_feed.text)

        invest = self.client.post(
            f"/api/beo/{beo_id}/invest",
            json={"beo_id": beo_id, "amount_units": 1000, "idempotency_key": "route-invest-0001"},
            headers=write_headers,
        )
        self.assertEqual(invest.status_code, 201, invest.text)
        self.assertEqual(invest.json()["split"]["creator_units"], 850)
        self.assertEqual(invest.json()["split"]["commons_units"], 150)

        investments = self.client.get(f"/api/beo/{beo_id}/investments")
        self.assertEqual(investments.status_code, 200, investments.text)
        self.assertEqual(len(investments.json()), 1)

        funded_feed = self.client.get("/api/feed?limit=20")
        self.assertEqual(funded_feed.status_code, 200, funded_feed.text)
        funded_item = next(item for item in funded_feed.json() if item.get("title") == "Route test action")
        self.assertGreaterEqual(funded_item["investment_count"], 1)
        self.assertGreaterEqual(funded_item["investor_count"], 1)
        self.assertIn("local_funding_candidate", funded_item)

        love = self.client.get("/api/love")
        self.assertEqual(love.status_code, 200, love.text)
        self.assertEqual(love.json()["totals"]["investments"], 1)

        security = self.client.get(f"/api/security/{beo_id}")
        self.assertEqual(security.status_code, 200, security.text)
        self.assertIn("generation", security.json())

        rotated = self.client.post(f"/api/security/{beo_id}/rotate", headers=write_headers)
        self.assertEqual(rotated.status_code, 200, rotated.text)
        self.assertIn("generation", rotated.json())

        entries = self.client.get("/api/akashic/entries")
        self.assertEqual(entries.status_code, 200, entries.text)
        akashic_data = entries.json()
        self.assertTrue(akashic_data)

        verify = self.client.get("/api/akashic/verify")
        self.assertEqual(verify.status_code, 200, verify.text)
        self.assertTrue(verify.json()["valid"])

        ussd = self.client.post(
            "/api/ussd/simulate",
            json={"phone": "+254700000099", "text": "", "session_id": "ussd-route-0001"},
        )
        self.assertEqual(ussd.status_code, 200, ussd.text)
        self.assertIn("Create a BEO", ussd.json()["response"])

    def test_ussd_simulator_and_callback_guards(self):
        previous_simulator = os.environ.get("TRION_USSD_SIMULATOR_ENABLED")
        previous_secret = os.environ.get("TRION_USSD_CALLBACK_SECRET")
        try:
            os.environ["TRION_USSD_SIMULATOR_ENABLED"] = "false"
            disabled = self.client.post(
                "/api/ussd/simulate",
                json={"phone": "+254700000201", "text": "", "session_id": "ussd-guard-1"},
            )
            self.assertEqual(disabled.status_code, 403, disabled.text)

            os.environ["TRION_USSD_SIMULATOR_ENABLED"] = "true"
            os.environ["TRION_USSD_CALLBACK_SECRET"] = "guard-secret-123456"
            rejected = self.client.post(
                "/api/ussd",
                data={"phone": "+254700000202", "text": "", "session_id": "ussd-guard-2"},
            )
            self.assertEqual(rejected.status_code, 403, rejected.text)
            accepted = self.client.post(
                "/api/ussd",
                data={
                    "phone": "+254700000202",
                    "text": "",
                    "session_id": "ussd-guard-3",
                    "secret": "guard-secret-123456",
                },
            )
            self.assertEqual(accepted.status_code, 200, accepted.text)
            self.assertIn("Create a BEO", accepted.text)
        finally:
            if previous_simulator is None:
                os.environ.pop("TRION_USSD_SIMULATOR_ENABLED", None)
            else:
                os.environ["TRION_USSD_SIMULATOR_ENABLED"] = previous_simulator
            if previous_secret is None:
                os.environ.pop("TRION_USSD_CALLBACK_SECRET", None)
            else:
                os.environ["TRION_USSD_CALLBACK_SECRET"] = previous_secret

    def test_notification_mark_read_and_investments_validation(self):
        # auth_setup() registers once per class; log in directly here.
        self.client.post(
            "/api/auth/register",
            json={"username": "routetest", "password": "A strong password 2040"},
            headers=self.origin_headers(),
        )
        login = self.client.post(
            "/api/auth/login",
            json={"username": "routetest", "password": "A strong password 2040"},
            headers=self.origin_headers(),
        )
        self.assertEqual(login.status_code, 200, login.text)
        write_headers = self.write_headers()
        with self.app_module.db() as connection:
            user_id = connection.execute(
                "SELECT id FROM users WHERE username='routetest'"
            ).fetchone()["id"]
            connection.execute(
                "INSERT INTO notifications(id,user_id,event_type,actor_id,creation_id,payload_json,is_read,created_at) "
                "VALUES(?,?,?,?,?, ?,0,?)",
                (
                    "notif-test-0001",
                    user_id,
                    "connection.accepted",
                    None,
                    None,
                    "{}",
                    self.app_module.utc_now(),
                ),
            )
        marked = self.client.post(
            "/api/notifications/notif-test-0001/read", headers=write_headers
        )
        self.assertEqual(marked.status_code, 200, marked.text)
        self.assertTrue(marked.json()["read"])
        listing = self.client.get("/api/notifications")
        self.assertEqual(listing.status_code, 200, listing.text)
        item = next(row for row in listing.json() if row["id"] == "notif-test-0001")
        self.assertTrue(bool(item["is_read"]))

        invalid = self.client.get("/api/beo/not-a-beo/investments")
        self.assertEqual(invalid.status_code, 422, invalid.text)

    def test_action_requires_auth_and_valid_idempotency_key(self):
        creation = self.client.post(
            "/api/creations",
            json={
                "title": "Unauth creation",
                "creator": "someone",
                "domain": "Water",
                "entity_kind": "Person",
                "summary": "A creation without authentication.",
                "tags": [],
                "public": False,
            },
            headers=self.origin_headers(),
        )
        self.assertIn(creation.status_code, (401, 403), creation.text)

        action = self.client.post(
            "/api/actions",
            json={"action_type": "observe", "title": "Missing BEO action"},
            headers=self.origin_headers(),
        )
        self.assertIn(action.status_code, (401, 403), action.text)

        rotate = self.client.post("/api/security/beo_" + "0" * 64 + "/rotate", headers=self.origin_headers())
        self.assertIn(rotate.status_code, (401, 403), rotate.text)


if __name__ == "__main__":
    unittest.main()

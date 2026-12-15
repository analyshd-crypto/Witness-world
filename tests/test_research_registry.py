import importlib
import os
import tempfile
import unittest


class ResearchRegistryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="witness-world-research-")
        cls.previous_db = os.environ.get("TRION_DB_PATH")
        cls.previous_url = os.environ.pop("TRION_DATABASE_URL", None)
        cls.previous_media_dir = os.environ.get("TRION_MEDIA_DIR")
        os.environ["TRION_DB_PATH"] = os.path.join(cls.temp_dir.name, "research.sqlite3")
        os.environ["TRION_MEDIA_DIR"] = os.path.join(cls.temp_dir.name, "media")
        from fastapi.testclient import TestClient

        database_module = importlib.import_module("backend.database")
        importlib.reload(database_module)
        app_module = importlib.import_module("backend.main")
        importlib.reload(app_module)
        cls.app_module = app_module
        if os.path.abspath(database_module.DB_PATH) != os.path.abspath(os.environ["TRION_DB_PATH"]):
            raise RuntimeError("Research-registry tests must use their isolated temporary database.")
        cls.author = TestClient(app_module.app)
        cls.reporter = TestClient(app_module.app)
        cls.public = TestClient(app_module.app)
        for client in (cls.author, cls.reporter, cls.public):
            client.__enter__()

    @classmethod
    def tearDownClass(cls):
        for client in (cls.public, cls.reporter, cls.author):
            client.__exit__(None, None, None)
        if cls.previous_db is None:
            os.environ.pop("TRION_DB_PATH", None)
        else:
            os.environ["TRION_DB_PATH"] = cls.previous_db
        if cls.previous_url is not None:
            os.environ["TRION_DATABASE_URL"] = cls.previous_url
        if cls.previous_media_dir is None:
            os.environ.pop("TRION_MEDIA_DIR", None)
        else:
            os.environ["TRION_MEDIA_DIR"] = cls.previous_media_dir
        cls.temp_dir.cleanup()

    @staticmethod
    def write_headers(client):
        return {
            "Origin": "http://testserver",
            "X-CSRF-Token": client.cookies.get("trion_csrf", ""),
        }

    def register(self, client, username):
        response = client.post(
            "/api/auth/register",
            json={"username": username, "password": "research registry password 2040"},
            headers={"Origin": "http://testserver"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_private_drafts_publication_report_privacy_and_erasure(self):
        author_account = self.register(self.author, "research_author")
        reporter_account = self.register(self.reporter, "research_reporter")

        claim_payload = {
            "title": "Entity resolution must survive held-out actors",
            "domain": "Entity resolution",
            "claim_statement": "The proposed entity resolution score clusters known unified actors above the stated audit threshold.",
            "method": "Use a preregistered, held-out set of actors with independently documented shared-control relationships.",
            "falsification_criteria": "The claim is contradicted if fewer than 95 percent of the held-out unified actors are clustered.",
        }
        created = self.author.post("/api/research/claims", json=claim_payload, headers=self.write_headers(self.author))
        self.assertEqual(created.status_code, 201, created.text)
        claim = created.json()
        claim_id = claim["id"]
        self.assertEqual(claim["visibility"], "private")
        self.assertTrue(claim["is_owner"])
        self.assertEqual(self.public.get("/api/research/claims").json(), [])
        self.assertEqual(self.public.get(f"/api/research/claims/{claim_id}").status_code, 404)
        self.assertEqual(self.reporter.get("/api/research/claims").json(), [])

        self.assertEqual(
            self.author.post(f"/api/research/claims/{claim_id}/publish", headers={"Origin": "http://testserver"}).status_code,
            403,
        )
        self.assertEqual(
            self.reporter.post(f"/api/research/claims/{claim_id}/publish", headers=self.write_headers(self.reporter)).status_code,
            404,
        )
        published = self.author.post(f"/api/research/claims/{claim_id}/publish", headers=self.write_headers(self.author))
        self.assertEqual(published.status_code, 200, published.text)
        self.assertEqual(published.json()["visibility"], "public")
        self.assertEqual(len(self.public.get("/api/research/claims").json()), 1)
        self.assertEqual(self.author.put(f"/api/research/claims/{claim_id}", json=claim_payload, headers=self.write_headers(self.author)).status_code, 409)
        self.assertEqual(self.reporter.delete(f"/api/research/claims/{claim_id}", headers=self.write_headers(self.reporter)).status_code, 404)

        evidence_payload = {
            "evidence_type": "dataset",
            "reported_outcome": "reported_refutes",
            "title": "Initial held-out replication",
            "detail": "This report records a preliminary replication result. It is not an independently reviewed conclusion.",
            "source_uri": "https://example.org/research/replication-1",
            "visibility": "private",
        }
        bad_link = {**evidence_payload, "source_uri": "javascript:alert(1)"}
        invalid = self.reporter.post(f"/api/research/claims/{claim_id}/evidence", json=bad_link, headers=self.write_headers(self.reporter))
        self.assertEqual(invalid.status_code, 422)
        submitted = self.reporter.post(f"/api/research/claims/{claim_id}/evidence", json=evidence_payload, headers=self.write_headers(self.reporter))
        self.assertEqual(submitted.status_code, 201, submitted.text)
        evidence = submitted.json()
        self.assertEqual(evidence["visibility"], "private")
        self.assertEqual(self.public.get(f"/api/research/claims/{claim_id}").json()["evidence"], [])
        self.assertEqual(self.author.get(f"/api/research/claims/{claim_id}").json()["evidence"], [])
        reporter_view = self.reporter.get(f"/api/research/claims/{claim_id}").json()["evidence"]
        self.assertEqual(len(reporter_view), 1)
        self.assertTrue(reporter_view[0]["can_withdraw"])

        published_evidence = self.reporter.post(
            f"/api/research/evidence/{evidence['id']}/publish", headers=self.write_headers(self.reporter)
        )
        self.assertEqual(published_evidence.status_code, 200, published_evidence.text)
        public_evidence = self.public.get(f"/api/research/claims/{claim_id}").json()["evidence"]
        self.assertEqual(public_evidence[0]["reported_outcome"], "reported_refutes")
        self.assertFalse(public_evidence[0]["can_withdraw"])
        self.assertIn("provenance_hash", public_evidence[0])

        exported_reporter = self.reporter.get("/api/privacy/export")
        self.assertEqual(exported_reporter.status_code, 200)
        self.assertEqual(len(exported_reporter.json()["research_evidence"]), 1)
        self.assertEqual(len(exported_reporter.json()["research_claims"]), 0)

        deleted_reporter = self.reporter.request(
            "DELETE",
            "/api/auth/account",
            json={"current_password": "research registry password 2040"},
            headers=self.write_headers(self.reporter),
        )
        self.assertEqual(deleted_reporter.status_code, 200, deleted_reporter.text)
        self.assertEqual(self.public.get(f"/api/research/claims/{claim_id}").json()["evidence"], [])

        owner_export = self.author.get("/api/privacy/export").json()
        self.assertEqual(len(owner_export["research_claims"]), 1)
        self.assertEqual(owner_export["research_claims"][0]["id"], claim_id)
        unpublish = self.author.post(f"/api/research/claims/{claim_id}/unpublish", headers=self.write_headers(self.author))
        self.assertEqual(unpublish.status_code, 200, unpublish.text)
        self.assertEqual(unpublish.json()["visibility"], "private")
        self.assertEqual(self.public.get(f"/api/research/claims/{claim_id}").status_code, 404)
        removed = self.author.delete(f"/api/research/claims/{claim_id}", headers=self.write_headers(self.author))
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertEqual(self.author.get("/api/research/claims").json(), [])

        with self.app_module.db() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) AS n FROM research_claims").fetchone()["n"], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) AS n FROM research_evidence").fetchone()["n"], 0)
            self.assertIsNotNone(author_account["user"]["id"])
            self.assertIsNotNone(reporter_account["user"]["id"])


if __name__ == "__main__":
    unittest.main()

import importlib
import os
import tempfile
import unittest


PNG_1X1 = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360000002000100e221bc330000000049454e44ae426082"
)


class CommentsAndArchetypeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="witness-world-community-")
        os.environ["TRION_DB_PATH"] = os.path.join(cls.temp_dir.name, "community.sqlite3")
        os.environ["TRION_MEDIA_DIR"] = os.path.join(cls.temp_dir.name, "media")
        from fastapi.testclient import TestClient

        database_module = importlib.import_module("backend.database")
        importlib.reload(database_module)
        app_module = importlib.import_module("backend.main")
        importlib.reload(app_module)
        cls.app_module = app_module
        cls.database_module = database_module
        if os.path.abspath(database_module.DB_PATH) != os.path.abspath(os.environ["TRION_DB_PATH"]):
            raise RuntimeError("Tests must use their isolated temporary database.")
        cls.client = TestClient(app_module.app)
        cls.client.__enter__()
        cls.sessions = {}
        cls.register_user("creator_one")
        cls.register_user("commenter_two")
        cls.register_user("commenter_three")

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        cls.temp_dir.cleanup()

    @staticmethod
    def origin_headers():
        return {"Origin": "http://testserver"}

    @classmethod
    def register_user(cls, username):
        response = cls.client.post(
            "/api/auth/register",
            json={"username": username, "password": "A strong password 2055"},
            headers=cls.origin_headers(),
        )
        assert response.status_code == 201, response.text
        cls.sessions[username] = {
            "cookies": dict(cls.client.cookies),
            "csrf": cls.client.cookies.get("trion_csrf", ""),
            "user_id": response.json()["user"]["id"],
        }

    def use_user(self, username):
        session = self.sessions[username]
        self.client.cookies.clear()
        for key, value in session["cookies"].items():
            self.client.cookies.set(key, value)
        return {"Origin": "http://testserver", "X-CSRF-Token": session["csrf"]}

    def test_a_creation_media_preview_and_comments(self):
        owner_headers = self.use_user("creator_one")
        created = self.client.post(
            "/api/creations",
            json={
                "title": "A photo of the shared garden",
                "creator": "Creator One",
                "location": "Nairobi, Kenya",
                "domain": "Community",
                "entity_kind": "Person",
                "summary": "A public record with a photo, witnesses and a conversation.",
                "tags": ["garden", "community"],
                "public": True,
            },
            headers=owner_headers,
        )
        self.assertEqual(created.status_code, 201, created.text)
        creation_id = created.json()["id"]

        uploaded = self.client.post(
            f"/api/creations/{creation_id}/media",
            files={"file": ("garden.png", PNG_1X1, "image/png")},
            headers=owner_headers,
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        media = uploaded.json()
        self.assertEqual(media["media_type"], "image")

        listed = self.client.get("/api/creations")
        self.assertEqual(listed.status_code, 200, listed.text)
        item = next(row for row in listed.json() if row["id"] == creation_id)
        self.assertEqual(item["media_count"], 1)
        self.assertEqual(item["comment_count"], 0)
        self.assertEqual(item["preview_media"][0]["url"], media["url"])
        fetched_media = self.client.get(media["url"])
        self.assertEqual(fetched_media.status_code, 200)
        self.assertEqual(fetched_media.headers["content-type"], "image/png")

        commenter_headers = self.use_user("commenter_two")
        before = self.client.get(f"/api/creations/{creation_id}/comments")
        self.assertEqual(before.status_code, 200, before.text)
        self.assertEqual(before.json(), [])

        added = self.client.post(
            f"/api/creations/{creation_id}/comments",
            json={"body": "This is a helpful public record."},
            headers=commenter_headers,
        )
        self.assertEqual(added.status_code, 201, added.text)
        comment = added.json()
        self.assertEqual(comment["username"], "commenter_two")
        self.assertTrue(comment["is_owner"])
        self.assertTrue(comment["can_delete"])

        listed_comments = self.client.get(f"/api/creations/{creation_id}/comments")
        self.assertEqual(listed_comments.status_code, 200, listed_comments.text)
        self.assertEqual(len(listed_comments.json()), 1)
        self.assertEqual(listed_comments.json()[0]["body"], "This is a helpful public record.")

        listed_again = self.client.get("/api/creations")
        item = next(row for row in listed_again.json() if row["id"] == creation_id)
        self.assertEqual(item["comment_count"], 1)

        owner_notifications = self.use_user("creator_one")
        inbox = self.client.get("/api/notifications")
        self.assertEqual(inbox.status_code, 200, inbox.text)
        self.assertTrue(any(row["event_type"] == "comment.received" for row in inbox.json()))

        third_headers = self.use_user("commenter_three")
        forbidden = self.client.delete(
            f"/api/creations/{creation_id}/comments/{comment['id']}",
            headers=third_headers,
        )
        self.assertEqual(forbidden.status_code, 403, forbidden.text)

        owner_headers = self.use_user("creator_one")
        removed = self.client.delete(
            f"/api/creations/{creation_id}/comments/{comment['id']}",
            headers=owner_headers,
        )
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertTrue(removed.json()["deleted"])

    def test_b_private_creation_rejects_public_comments(self):
        owner_headers = self.use_user("creator_one")
        created = self.client.post(
            "/api/creations",
            json={
                "title": "A private draft note",
                "creator": "Creator One",
                "domain": "Community",
                "entity_kind": "Person",
                "summary": "This record stays private until the author chooses to share it.",
                "tags": ["draft"],
                "public": False,
            },
            headers=owner_headers,
        )
        self.assertEqual(created.status_code, 201, created.text)
        creation_id = created.json()["id"]

        commenter_headers = self.use_user("commenter_two")
        hidden = self.client.get(f"/api/creations/{creation_id}/comments")
        self.assertEqual(hidden.status_code, 404, hidden.text)
        denied = self.client.post(
            f"/api/creations/{creation_id}/comments",
            json={"body": "Private records should stay private."},
            headers=commenter_headers,
        )
        self.assertEqual(denied.status_code, 404, denied.text)

        owner_headers = self.use_user("creator_one")
        owner_view = self.client.get(f"/api/creations/{creation_id}/comments")
        self.assertEqual(owner_view.status_code, 200, owner_view.text)
        self.assertEqual(owner_view.json(), [])
        owner_comment = self.client.post(
            f"/api/creations/{creation_id}/comments",
            json={"body": "A private note for the owner."},
            headers=owner_headers,
        )
        self.assertEqual(owner_comment.status_code, 409, owner_comment.text)

    def test_c_archetype_catalog_has_images_and_prototypes(self):
        response = self.client.get("/api/archetypes")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(len(body["archetypes"]), 8)
        names = {entry["name"] for entry in body["archetypes"]}
        self.assertEqual(names, {"Steward", "Builder", "Witness", "Weaver", "Teacher", "Guardian", "Healer", "Explorer"})
        for entry in body["archetypes"]:
            self.assertEqual(entry["image_url"], f"/assets/archetypes/{entry['slug']}.jpg")
            self.assertTrue(entry["description"])
            self.assertEqual(len(entry["prototype_vector"]), 9)
            self.assertEqual(len(entry["feature_order"]), 9)
            self.assertEqual(entry["basis"], "local_scoring_prototype_not_measurement")


if __name__ == "__main__":
    unittest.main()

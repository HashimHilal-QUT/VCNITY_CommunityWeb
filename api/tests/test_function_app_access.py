"""HTTP contract tests for the current VCNITY FastAPI backend."""
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import app
from api import function_app as backend


class ApiAccessTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()

    def test_health(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertIn("VCNITY Community Hub API is running", response.json()["message"])
        self.assertEqual(response.json()["data"]["community_id"], backend.COMMUNITY_ID)
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_public_static_files(self):
        for path in ("/", "/index.html", "/app.js", "/manifest.json", "/service-worker.js",
                     "/pages/login.html", "/icons/icon-192.png"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)
        self.assertEqual(self.client.get("/api/not-an-endpoint").status_code, 404)

    def test_events_public(self):
        with patch.object(backend, "content_rows", return_value=[{"id": "1", "title": "Event"}]):
            response = self.client.get("/api/events")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"][0]["id"], "1")

    def test_private_endpoints(self):
        for path in ("auth/me", "knowledge", "members", "users", "dashboard/summary"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get("/api/" + path).status_code, 401)

    def test_registration_disabled(self):
        self.assertEqual(self.client.post("/api/register", json={}).status_code, 410)

    def test_no_login_mutations(self):
        for path, method in (("events", "POST"), ("events/abc", "PUT"), ("knowledge/abc", "DELETE"),
                             ("members", "POST"), ("members/abc", "PUT"), ("media/upload", "POST"),
                             ("users", "POST")):
            with self.subTest(path=path, method=method):
                self.assertEqual(self.client.request(method, "/api/" + path, json={}).status_code, 401)

    def test_role_denied(self):
        with patch.object(backend, "current_user", return_value={"role": backend.ROLE_MEMBER}):
            self.assertEqual(self.client.post("/api/events", json={"title": "Event"}).status_code, 403)
            self.assertEqual(self.client.get("/api/dashboard/summary").status_code, 403)

    def test_admin_summary(self):
        counts = {backend.TABLE_MEMBERS: [{}, {}], backend.TABLE_EVENTS: [{}],
                  backend.TABLE_KNOWLEDGE: [{}, {}, {}]}
        with patch.object(backend, "current_user", return_value={"role": backend.ROLE_ADMIN}), \
             patch.object(backend, "list_table_rows", side_effect=lambda name: counts[name]):
            response = self.client.get("/api/dashboard/summary")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"], {"members": 2, "events": 1, "knowledge": 3})

    def test_admin_event_update_uses_route_parameter_and_json(self):
        with patch.object(backend, "current_user", return_value={"role": backend.ROLE_ADMIN}), \
             patch.object(backend, "update_content", return_value={"title": "Updated"}) as update:
            response = self.client.put("/api/events/item-123", json={"title": "Updated"})
        self.assertEqual(response.status_code, 200)
        args = update.call_args.args
        self.assertEqual(args[2], "item-123")
        self.assertEqual(args[0].get_json()["title"], "Updated")

    def test_auth_headers(self):
        for headers in ({"X-Session-Id": "abc"}, {"Authorization": "Session abc"}):
            with self.subTest(headers=headers), patch.object(backend, "current_user") as user:
                user.side_effect = lambda req: {"session_id": backend.session_id_from_req(req)}
                response = self.client.get("/api/auth/me", headers=headers)
                self.assertEqual(response.json()["data"]["session_id"], "abc")

    def test_login_response_keeps_contract_and_hides_hash(self):
        user = {"email": "member@example.com", "role": "member", "password_hash": "test",
                "status": "approved"}
        with patch.object(backend, "get_user", return_value=user), \
             patch.object(backend, "verify_password", return_value=True), \
             patch.object(backend, "create_session", return_value={"session_id": "fake-session"}):
            response = self.client.post("/api/auth/login", json={"email": user["email"], "password": "test"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["session_id"], "fake-session")
        self.assertNotIn("password_hash", response.json()["data"]["user"])

    def test_sync_member_user_preserves_schema(self):
        with patch.object(backend, "get_user", return_value={}), \
             patch.object(backend, "hash_password", return_value="hashed"), \
             patch.object(backend, "table") as table:
            result = backend.sync_member_user({"member_id": "member-1", "email": "Test@Example.com",
                                               "mobile": "1234567", "role": "contributor", "status": "active"})
        self.assertEqual(result["RowKey"], "test@example.com")
        self.assertEqual(result["linked_member_id"], "member-1")
        self.assertEqual(result["password_hash"], "hashed")
        table.return_value.upsert_entity.assert_called_once_with(result)

    def test_site_image_bytes(self):
        with patch.object(backend, "blob_service") as service:
            blob = service.return_value.get_blob_client.return_value
            blob.download_blob.return_value.readall.return_value = b"fake-image"
            response = self.client.get("/api/site-image/example.png")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"fake-image")
        self.assertEqual(response.headers["content-type"], "image/png")

    def test_storage_exception_does_not_disclose_details(self):
        with patch.object(backend, "get_user", side_effect=RuntimeError("secret-connection-details")):
            response = self.client.post("/api/auth/login", json={"email": "x@example.com"})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("secret-connection-details", response.text)


if __name__ == "__main__":
    unittest.main()

"""HTTP contract tests for the current VCNITY FastAPI backend."""
import os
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
                     "/pages/login.html", "/pages/register.html", "/icons/icon-192.png"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)
        self.assertEqual(self.client.get("/api/not-an-endpoint").status_code, 404)

    def test_events_public(self):
        with patch.object(backend, "content_rows", return_value=[{"id": "1", "title": "Event"}]):
            response = self.client.get("/api/events")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"][0]["id"], "1")

    def test_private_endpoints(self):
        for path in ("auth/me", "knowledge", "members", "users", "registrations", "dashboard/summary"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get("/api/" + path).status_code, 401)

    def test_registration_page_has_no_role_selector(self):
        html = self.client.get("/pages/register.html").text
        self.assertIn("you@vcnity.world", html)
        self.assertIn('id="registrationForm"', html)
        self.assertNotIn('<select', html)
        self.assertNotIn('name="role"', html)

    def test_registration_requires_valid_data(self):
        self.assertEqual(self.client.post("/api/register", json={}).status_code, 400)

    def test_image_urls_accept_hosted_and_static_paths_only(self):
        self.assertEqual(backend.validate_image_url("https://images.example.org/photo.jpg"),
                         "https://images.example.org/photo.jpg")
        self.assertEqual(backend.validate_image_url("/assets/photo.jpg"), "/assets/photo.jpg")
        for value in ("javascript:alert(1)", "//images.example.org/photo.jpg", "data:image/png;base64,abc"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                backend.validate_image_url(value)

    def test_storage_backend_can_select_mongodb_and_independent_media_backend(self):
        with patch.dict(os.environ, {"STORAGE_BACKEND": "mongodb", "MEDIA_BACKEND": ""}):
            self.assertEqual(backend.storage_backend(), "mongodb")
            self.assertEqual(backend.media_backend(), "mongodb")
        with patch.dict(os.environ, {"STORAGE_BACKEND": "mongodb", "MEDIA_BACKEND": "filesystem"}):
            self.assertEqual(backend.media_backend(), "filesystem")

    def test_uploaded_media_serves_mongodb_or_filesystem_image(self):
        with patch.object(backend, "media_backend", return_value="mongodb"), \
             patch.object(backend, "blob_service") as service:
            blob = service.return_value.get_blob_client.return_value
            blob.download_blob.return_value.readall.return_value = b"fake-image"
            response = self.client.get("/api/media/images/example.png")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"fake-image")
        self.assertEqual(response.headers["content-type"], "image/png")
        self.assertEqual(self.client.get("/api/media/not-a-container/example.png").status_code, 404)

    def test_no_login_mutations(self):
        for path, method in (("events", "POST"), ("events/abc", "PUT"), ("knowledge/abc", "DELETE"),
                             ("members", "POST"), ("members/abc", "PUT"), ("media/upload", "POST"),
                             ("users", "POST"), ("registrations/review", "POST")):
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

    def test_sync_member_user_preserves_chosen_password(self):
        existing = {"email": "test@example.com", "password_hash": "user-selected-hash",
                    "status": "approved", "role": "member"}
        with patch.object(backend, "get_user", return_value=existing), \
             patch.object(backend, "table") as table:
            result = backend.sync_member_user({"member_id": "member-1", "email": "Test@Example.com",
                                               "mobile": "1234567", "role": "contributor", "status": "active"})
        self.assertEqual(result["RowKey"], "test@example.com")
        self.assertEqual(result["linked_member_id"], "member-1")
        self.assertEqual(result["password_hash"], "user-selected-hash")
        self.assertNotIn("password_hash", table.return_value.update_entity.call_args.args[0])

    def test_member_profile_cannot_approve_pending_registration(self):
        with patch.object(backend, "get_user", return_value={"status": "pending"}), \
             patch.object(backend, "table") as table:
            result = backend.sync_member_user({"member_id": "member-1", "email": "test@example.com",
                                               "mobile": "1234567", "role": "admin", "status": "active"})
        self.assertIsNone(result)
        table.assert_not_called()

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


class FakeEntity(dict):
    def __init__(self, data, revision=1):
        super().__init__(data)
        self.metadata = {"etag": str(revision)}


class FakeTable:
    def __init__(self):
        self.rows = {}

    def create_entity(self, entity):
        key = (entity["PartitionKey"], entity["RowKey"])
        if key in self.rows:
            raise backend.ResourceExistsError("duplicate")
        self.rows[key] = FakeEntity(entity)

    def get_entity(self, partition_key, row_key):
        try:
            row = self.rows[(partition_key, row_key)]
            return FakeEntity(row, row.metadata["etag"])
        except KeyError:
            raise backend.ResourceNotFoundError("missing")

    def query_entities(self, query_filter, parameters):
        return [row for (partition, _), row in self.rows.items()
                if partition == parameters["partition"] and
                ("email" not in parameters or row.get("email") == parameters["email"])]

    def update_entity(self, entity, etag=None, match_condition=None):
        key = (entity["PartitionKey"], entity["RowKey"])
        row = self.get_entity(*key)
        if etag is not None and row.metadata["etag"] != etag:
            raise backend.ResourceModifiedError("changed")
        self.rows[key] = FakeEntity({**row, **entity}, int(row.metadata["etag"]) + 1)

    def upsert_entity(self, entity):
        key = (entity["PartitionKey"], entity["RowKey"])
        if key in self.rows:
            self.update_entity(entity)
        else:
            self.create_entity(entity)


class RegistrationTests(unittest.TestCase):
    password = "prototype-test-password"
    admin_email = "administrator@vcnity.world"

    def setUp(self):
        self.client = TestClient(app)
        self.tables = {backend.TABLE_USERS: FakeTable(), backend.TABLE_SESSIONS: FakeTable(),
                       backend.TABLE_MEMBERS: FakeTable(), backend.TABLE_EVENTS: FakeTable(),
                       backend.TABLE_KNOWLEDGE: FakeTable()}
        patches = [
            patch.object(backend, "table", side_effect=lambda name: self.tables[name]),
            patch.object(backend, "hash_password", side_effect=lambda pw: "testhash:" + pw),
            patch.object(backend, "verify_password", side_effect=lambda pw, h: h == "testhash:" + pw),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.client.close)
        backend.save_user(self.admin_email, "Administrator", self.password, "admin")
        self.admin_headers = self.sign_in(self.admin_email)

    def sign_in(self, email):
        response = self.client.post("/api/auth/login", json={"email": email, "password": self.password})
        self.assertEqual(response.status_code, 200)
        return {"X-Session-Id": response.json()["data"]["session_id"]}

    def register(self, email, **extra):
        return self.client.post("/api/register", json={
            "full_name": "New Member", "email": email, "password": self.password, **extra
        })

    def review(self, email, role="member", decision="approve", headers=None):
        return self.client.post("/api/registrations/review",
                                headers=self.admin_headers if headers is None else headers,
                                json={"email": email, "decision": decision, "role": role})

    def test_public_registration_ignores_role_and_status_and_requires_approval(self):
        email = "new@example.org"
        response = self.register(email, role="admin", status="approved")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["data"], {"status": "pending"})
        row = backend.get_user(email)
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["role"], "")
        self.assertNotIn(self.password, response.text)
        pending_login = self.client.post("/api/auth/login", json={"email": email, "password": self.password})
        self.assertEqual(pending_login.status_code, 403)
        self.assertEqual(self.register(email).status_code, 409)
        pending_list = self.client.get("/api/registrations", headers=self.admin_headers)
        self.assertEqual(pending_list.status_code, 200)
        self.assertEqual(pending_list.json()["data"][0]["email"], email)
        self.assertNotIn("password_hash", pending_list.text)
        self.assertEqual(self.review(email, "member").status_code, 200)
        self.assertEqual(self.client.get("/api/registrations", headers=self.admin_headers).json()["data"], [])
        headers = self.sign_in(email)
        me = self.client.get("/api/auth/me", headers=headers)
        self.assertEqual(me.json()["data"]["role"], "member")
        self.assertEqual(self.client.get("/api/members", headers=headers).status_code, 200)
        self.assertEqual(self.client.post("/api/events", headers=headers, json={"title": "No"}).status_code, 403)

    def test_only_admin_can_review_and_assign_three_roles(self):
        contributor = "contributor@example.org"
        member = "member@example.net"
        new_admin = "second-admin@vcnity.world"
        for email, role in ((contributor, "contributor"), (member, "member"), (new_admin, "admin")):
            self.assertEqual(self.register(email).status_code, 201)
            self.assertEqual(self.review(email, "reader").status_code, 400)
            self.assertEqual(self.review(email, role).status_code, 200)
            self.assertEqual(backend.get_user(email)["role"], role)
        for user in (contributor, member):
            headers = self.sign_in(user)
            self.assertEqual(self.client.get("/api/registrations", headers=headers).status_code, 403)
            self.assertEqual(self.review("pending@example.org", headers=headers).status_code, 403)
        self.assertEqual(self.client.get("/api/registrations").status_code, 401)
        self.assertEqual(self.review("pending@example.org", headers={}).status_code, 401)
        self.assertEqual(self.client.post("/api/events", headers=self.sign_in(contributor),
                                          json={"title": "Allowed"}).status_code, 201)
        self.assertEqual(self.client.get("/api/registrations", headers=self.sign_in(new_admin)).status_code, 200)

    def test_rejected_request_cannot_login_or_be_reviewed_twice(self):
        email = "rejected@example.net"
        self.assertEqual(self.register(email).status_code, 201)
        self.assertEqual(self.review(email, decision="reject").status_code, 200)
        self.assertEqual(self.review(email).status_code, 409)
        self.assertEqual(backend.get_user(email)["status"], "rejected")
        self.assertEqual(self.client.post("/api/auth/login", json={"email": email,
                                                                  "password": self.password}).status_code, 403)

    def test_duplicate_admin_registration_does_not_overwrite(self):
        before = backend.get_user(self.admin_email)
        self.assertEqual(self.register(self.admin_email, role="member").status_code, 409)
        self.assertEqual(backend.get_user(self.admin_email), before)

    def test_invalid_email_and_password_rejected(self):
        for email in ("bad email", "bad/example@domain.org", "invalid@domain"):
            self.assertEqual(self.register(email).status_code, 400)
        self.assertEqual(self.register("valid@example.org", password="short").status_code, 400)

    def test_pending_or_suspended_account_cannot_use_existing_session(self):
        email = "suspended@example.org"
        self.register(email)
        self.review(email)
        headers = self.sign_in(email)
        user = backend.get_user(email)
        self.tables[backend.TABLE_USERS].update_entity({
            "PartitionKey": backend.COMMUNITY_ID, "RowKey": email, "status": "suspended"
        })
        self.assertEqual(self.client.get("/api/auth/me", headers=headers).status_code, 401)

    def test_legacy_reader_signs_in_as_member(self):
        email = "legacy@example.org"
        backend.save_user(email, "Legacy", self.password, "member")
        self.tables[backend.TABLE_USERS].update_entity({
            "PartitionKey": backend.COMMUNITY_ID, "RowKey": email, "role": "reader"
        })
        headers = self.sign_in(email)
        self.assertEqual(self.client.get("/api/auth/me", headers=headers).json()["data"]["role"], "member")


if __name__ == "__main__":
    unittest.main()

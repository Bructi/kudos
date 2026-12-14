"""Tests for the Kudos app. Run from the project folder:

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from werkzeug.security import generate_password_hash

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

from app import create_app  # noqa: E402
from db import connect, init_db  # noqa: E402

PASSWORD = "Password123!"
# A cheap hash for tests. The app itself uses the werkzeug default.
HASH_METHOD = "pbkdf2:sha256:1000"


class KudosTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test.db"
        init_db(self.db_path)
        self.app = create_app(
            {"TESTING": True, "DATABASE": str(self.db_path), "SECRET_KEY": "test-key"}
        )
        self.client = self.app.test_client()
        self.add_user("Alice Nguyen", "alice@test.example", "employee")
        self.add_user("Bob Patel", "bob@test.example", "employee")
        self.add_user("Cara Diaz", "cara@test.example", "employee")
        self.add_user("Priya Raman", "admin@test.example", "admin")
        self.ids = self.user_ids()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # ------------------------------------------------------------- test tools
    def add_user(self, name: str, email: str, role: str = "employee") -> None:
        conn = connect(self.db_path)
        try:
            conn.execute(
                "INSERT INTO users (name, email, password_hash, role, created_at)"
                " VALUES (?, ?, ?, ?, '2024-01-01T00:00:00+00:00')",
                (name, email, generate_password_hash(PASSWORD, method=HASH_METHOD), role),
            )
            conn.commit()
        finally:
            conn.close()

    def user_ids(self) -> dict[str, int]:
        conn = connect(self.db_path)
        try:
            return {row["email"]: row["id"] for row in conn.execute("SELECT id, email FROM users")}
        finally:
            conn.close()

    def login(self, email: str = "alice@test.example"):
        response = self.client.post("/api/login", json={"email": email, "password": PASSWORD})
        self.assertEqual(200, response.status_code, response.get_json())
        return response

    def send_kudos(self, recipient: str = "bob@test.example", message: str = "Thank you for the help."):
        return self.client.post(
            "/api/kudos", json={"recipient_id": self.ids[recipient], "message": message}
        )

    def feed(self, **params):
        return self.client.get("/api/kudos", query_string=params).get_json()

    # ------------------------------------------------------------------ auth
    def test_feed_and_kudos_need_a_signed_in_user(self):
        self.assertEqual(401, self.client.get("/api/kudos").status_code)
        self.assertEqual(401, self.client.get("/api/me").status_code)
        self.assertEqual(
            401, self.client.post("/api/kudos", json={"recipient_id": 2, "message": "hi"}).status_code
        )

    def test_bad_password_and_unknown_email_look_the_same(self):
        wrong = self.client.post("/api/login", json={"email": "alice@test.example", "password": "nope"})
        unknown = self.client.post("/api/login", json={"email": "ghost@test.example", "password": "nope"})
        self.assertEqual(401, wrong.status_code)
        self.assertEqual(401, unknown.status_code)
        self.assertEqual(wrong.get_json(), unknown.get_json())

    def test_logout_ends_the_session(self):
        self.login()
        self.client.post("/api/logout", json={})
        self.assertEqual(401, self.client.get("/api/me").status_code)

    def test_api_never_returns_a_password_hash_or_other_emails(self):
        self.login()
        body = str(self.client.get("/api/me").get_json()) + str(
            self.client.get("/api/users").get_json()
        )
        self.assertNotIn("password", body)
        self.assertNotIn("@test.example", body)

    # ------------------------------------------------------------------ kudos
    def test_user_can_send_kudos_and_sees_it_in_the_feed(self):
        self.login()
        response = self.send_kudos(message="Thank you for covering the release.")
        self.assertEqual(201, response.status_code, response.get_json())
        kudos = response.get_json()["kudos"]
        self.assertEqual("Alice Nguyen", kudos["sender"]["name"])
        self.assertEqual("Bob Patel", kudos["recipient"]["name"])
        self.assertTrue(kudos["is_visible"])

        feed = self.feed()
        self.assertEqual(1, feed["total"])
        self.assertEqual("Thank you for covering the release.", feed["items"][0]["message"])

    def test_kudos_to_yourself_is_refused(self):
        self.login()
        response = self.client.post(
            "/api/kudos",
            json={"recipient_id": self.ids["alice@test.example"], "message": "I am great."},
        )
        self.assertEqual(422, response.status_code)
        self.assertEqual("recipient_id", response.get_json()["error"]["field"])

    def test_unknown_recipient_is_refused(self):
        self.login()
        response = self.client.post("/api/kudos", json={"recipient_id": 9999, "message": "Hello there."})
        self.assertEqual(404, response.status_code)

    def test_message_rules(self):
        self.login()
        cases = {
            "  ": "empty",
            "x": "too short",
            "This message has a link https://spam.example": "link",
            "You are an idiot": "blocked term",
            "a" * 501: "too long",
        }
        for text, label in cases.items():
            with self.subTest(label):
                response = self.send_kudos(message=text)
                self.assertEqual(422, response.status_code, text[:40])

    def test_same_message_to_same_person_twice_is_refused(self):
        self.login()
        self.assertEqual(201, self.send_kudos(message="Great work on the migration.").status_code)
        again = self.send_kudos(message="great work on the migration!!")
        self.assertEqual(409, again.status_code)
        self.assertEqual("duplicate", again.get_json()["error"]["code"])

    def test_rate_limit_stops_a_flood(self):
        self.login()
        for index in range(10):
            self.assertEqual(201, self.send_kudos(message=f"Thanks number {index}.").status_code)
        blocked = self.send_kudos(message="Thanks one more time.")
        self.assertEqual(429, blocked.status_code)

    def test_state_changing_calls_need_json(self):
        self.login()
        response = self.client.post("/api/kudos", data={"recipient_id": "2", "message": "hi"})
        self.assertEqual(415, response.status_code)

    def test_feed_is_paginated(self):
        self.login()
        for index in range(5):
            self.assertEqual(201, self.send_kudos(message=f"Kind words {index}").status_code)
        first = self.feed(page=1, per_page=2)
        self.assertEqual(2, len(first["items"]))
        self.assertTrue(first["has_more"])
        last = self.feed(page=3, per_page=2)
        self.assertEqual(1, len(last["items"]))
        self.assertFalse(last["has_more"])

    def test_page_size_is_capped(self):
        self.login()
        feed = self.feed(page=1, per_page=1000)
        self.assertEqual(50, feed["page_size"])

    # ------------------------------------------------------------- moderation
    def test_employee_cannot_moderate(self):
        self.login()
        kudos_id = self.send_kudos().get_json()["kudos"]["id"]
        self.assertEqual(403, self.client.post(f"/api/kudos/{kudos_id}/hide", json={}).status_code)
        self.assertEqual(403, self.client.delete(f"/api/kudos/{kudos_id}").status_code)
        self.assertEqual(403, self.client.get("/api/admin/flagged").status_code)

    def test_admin_hide_takes_kudos_off_the_feed_and_keeps_the_reason(self):
        self.login()
        kudos_id = self.send_kudos(message="Something unkind").get_json()["kudos"]["id"]

        self.login("admin@test.example")
        response = self.client.post(
            f"/api/kudos/{kudos_id}/hide", json={"reason": "Reported by two colleagues"}
        )
        self.assertEqual(200, response.status_code, response.get_json())
        self.assertFalse(response.get_json()["kudos"]["is_visible"])
        self.assertEqual("Reported by two colleagues",
                         response.get_json()["kudos"]["reason_for_moderation"])

        self.assertEqual(0, self.feed()["total"])

        flagged = self.client.get("/api/admin/flagged").get_json()["items"]
        self.assertEqual([kudos_id], [item["id"] for item in flagged])

        conn = connect(self.db_path)
        try:
            row = conn.execute(
                "SELECT action, reason FROM moderation_log WHERE kudos_id = ?", (kudos_id,)
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual(("hide", "Reported by two colleagues"), (row["action"], row["reason"]))

    def test_admin_can_restore_a_hidden_kudos(self):
        self.login()
        kudos_id = self.send_kudos(message="A kind message after all").get_json()["kudos"]["id"]
        self.login("admin@test.example")
        self.client.post(f"/api/kudos/{kudos_id}/hide", json={"reason": "looked odd"})
        response = self.client.post(f"/api/kudos/{kudos_id}/restore", json={})
        self.assertEqual(200, response.status_code)
        self.assertTrue(response.get_json()["kudos"]["is_visible"])
        self.assertEqual(1, self.feed()["total"])

    def test_admin_delete_removes_the_kudos_but_keeps_the_audit_copy(self):
        self.login()
        kudos_id = self.send_kudos(message="Delete me please").get_json()["kudos"]["id"]
        self.login("admin@test.example")

        response = self.client.delete(f"/api/kudos/{kudos_id}?reason=spam")
        self.assertEqual(204, response.status_code)
        self.assertEqual(0, self.feed()["total"])

        conn = connect(self.db_path)
        try:
            assert conn.execute("SELECT COUNT(*) FROM kudos").fetchone()[0] == 0
            row = conn.execute(
                "SELECT action, message_snapshot FROM moderation_log WHERE kudos_id = ?",
                (kudos_id,),
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual("delete", row["action"])
        self.assertEqual("Delete me please", row["message_snapshot"])

    def test_report_puts_kudos_in_the_admin_queue_once(self):
        self.login("bob@test.example")
        alice_says = self.client.post(
            "/api/kudos",
            json={"recipient_id": self.ids["cara@test.example"], "message": "Questionable message here"},
        )
        self.assertEqual(201, alice_says.status_code)
        kudos_id = alice_says.get_json()["kudos"]["id"]

        self.login("alice@test.example")
        first = self.client.post(f"/api/kudos/{kudos_id}/report", json={"reason": "spam"})
        self.assertEqual(201, first.status_code)
        second = self.client.post(f"/api/kudos/{kudos_id}/report", json={"reason": "spam"})
        self.assertEqual(409, second.status_code)

        self.login("admin@test.example")
        items = self.client.get("/api/admin/flagged").get_json()["items"]
        self.assertEqual(1, len(items))
        self.assertEqual(1, items[0]["report_count"])

    def test_hidden_kudos_cannot_be_reported(self):
        self.login()
        kudos_id = self.send_kudos(message="Some message to hide").get_json()["kudos"]["id"]
        self.login("admin@test.example")
        self.client.post(f"/api/kudos/{kudos_id}/hide", json={})
        response = self.client.post(f"/api/kudos/{kudos_id}/report", json={"reason": "again"})
        self.assertEqual(404, response.status_code)


if __name__ == "__main__":
    unittest.main(verbosity=2)

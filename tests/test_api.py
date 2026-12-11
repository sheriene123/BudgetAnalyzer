import hashlib
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import app as application
from werkzeug.security import generate_password_hash


class FlaskApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.database_path = Path(self.temp_dir.name) / "test_budget.db"

        self.connect_patcher = patch.object(
            application,
            "connect_db",
            side_effect=lambda: sqlite3.connect(self.database_path),
        )
        self.connect_patcher.start()
        self.addCleanup(self.connect_patcher.stop)

        # Exercise the application's schema creation against a temporary DB only.
        application.create_table()
        connection = sqlite3.connect(self.database_path)
        connection.execute(
            "INSERT INTO users (name, email, password) VALUES (?, ?, ?)",
            ("Test User", "test@example.com", generate_password_hash("test-password")),
        )
        self.user_id = connection.execute(
            "SELECT id FROM users WHERE email = ?", ("test@example.com",)
        ).fetchone()[0]
        connection.execute(
            "INSERT INTO users (name, email, password) VALUES (?, ?, ?)",
            ("Other User", "other@example.com", generate_password_hash("other-password")),
        )
        self.other_user_id = connection.execute(
            "SELECT id FROM users WHERE email = ?", ("other@example.com",)
        ).fetchone()[0]
        connection.commit()
        connection.close()

        self.client = application.app.test_client()

    def login_and_get_token(self):
        response = self.client.post(
            "/api/auth/login",
            json={"email": "test@example.com", "password": "test-password"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.is_json)
        return response.get_json()["token"]

    def token_headers(self, token=None):
        if token is None:
            token = self.login_and_get_token()
        return {"Authorization": f"Bearer {token}"}

    def test_api_login_success_and_invalid_credentials(self):
        success = self.client.post(
            "/api/auth/login",
            json={"email": "test@example.com", "password": "test-password"},
        )
        self.assertEqual(success.status_code, 200)
        self.assertEqual(success.get_json()["message"], "Authentication successful")
        token = success.get_json()["token"]
        token_hash = hashlib.sha256(token.encode()).hexdigest()

        connection = sqlite3.connect(self.database_path)
        row = connection.execute(
            "SELECT user_id, expires_at FROM api_tokens WHERE token_hash = ?",
            (token_hash,),
        ).fetchone()
        connection.close()
        self.assertEqual(row[0], self.user_id)
        self.assertGreater(row[1], int(time.time()))

        invalid = self.client.post(
            "/api/auth/login",
            json={"email": "test@example.com", "password": "wrong"},
        )
        self.assertEqual(invalid.status_code, 401)
        self.assertTrue(invalid.is_json)

    def test_login_requires_json_credentials(self):
        response = self.client.post("/api/auth/login", json={"email": ""})
        self.assertEqual(response.status_code, 400)
        self.assertTrue(response.is_json)

    def test_resource_endpoints_reject_missing_and_invalid_tokens(self):
        valid_bodies = {
            "income": {
                "source": "Pay", "amount": 10,
                "date": "2026-12-01", "category": "Work",
            },
            "expenses": {
                "name": "Meal", "amount": 10,
                "date": "2026-12-01", "category": "Food",
            },
            "budget": {"category": "Food", "amount": 10, "month": "2026-12"},
        }
        operations = []
        for resource, body in valid_bodies.items():
            collection = f"/api/{resource}"
            operations.extend((
                ("get", collection, None),
                ("post", collection, body),
                ("put", f"{collection}/1", body),
                ("delete", f"{collection}/1", None),
            ))

        for method, path, body in operations:
            with self.subTest(method=method, path=path):
                request_method = getattr(self.client, method)
                options = {}
                if body is not None:
                    options["json"] = body

                missing = request_method(path, **options)
                self.assertEqual(missing.status_code, 401)
                self.assertEqual(missing.get_json()["error"], "Authentication required.")

                invalid = request_method(
                    path,
                    headers={"Authorization": "Bearer invalid-token"},
                    **options,
                )
                self.assertEqual(invalid.status_code, 401)
                self.assertTrue(invalid.is_json)

    def test_all_resource_crud(self):
        token = self.login_and_get_token()
        headers = self.token_headers(token)
        resources = (
            ("income", {
                "source": "Salary",
                "amount": 1200,
                "date": "2026-12-01",
                "category": "Work",
            }),
            ("expenses", {
                "name": "Groceries",
                "amount": 50,
                "date": "2026-12-02",
                "category": "Food",
            }),
            ("budget", {
                "category": "Food",
                "amount": 400,
                "month": "2026-12",
            }),
        )

        for resource, payload in resources:
            with self.subTest(resource=resource):
                collection = f"/api/{resource}"
                initial = self.client.get(collection, headers=headers)
                self.assertEqual(initial.status_code, 200)
                self.assertEqual(initial.get_json(), {"success": True, "data": []})

                created = self.client.post(collection, json=payload, headers=headers)
                self.assertEqual(created.status_code, 201)
                self.assertTrue(created.get_json()["success"])
                record_id = created.get_json()["data"]["id"]

                listed = self.client.get(collection, headers=headers)
                self.assertEqual(len(listed.get_json()["data"]), 1)
                self.assertEqual(listed.get_json()["data"][0]["id"], record_id)

                updated_payload = dict(payload)
                updated_payload["amount"] += 1
                updated = self.client.put(
                    f"{collection}/{record_id}",
                    json=updated_payload,
                    headers=headers,
                )
                self.assertEqual(updated.status_code, 200)
                self.assertEqual(updated.get_json()["data"]["amount"], updated_payload["amount"])

                deleted = self.client.delete(
                    f"{collection}/{record_id}", headers=headers
                )
                self.assertEqual(deleted.status_code, 200)
                self.assertTrue(deleted.get_json()["success"])
                self.assertEqual(
                    self.client.get(collection, headers=headers).get_json()["data"],
                    [],
                )

    def test_invalid_payload_and_missing_record_responses(self):
        headers = self.token_headers()
        invalid = self.client.post(
            "/api/income",
            json={"source": "Salary", "amount": -1, "date": "2026-12-01", "category": "Work"},
            headers=headers,
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertTrue(invalid.is_json)

        missing = self.client.put(
            "/api/budget/9999",
            json={"category": "Food", "amount": 10, "month": "2026-12"},
            headers=headers,
        )
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.get_json()["error"], "Record not found.")

    def test_user_cannot_read_update_or_delete_another_users_record(self):
        other_records = (
            ("income", ("source", "amount", "date", "category", "user_id"),
             ("Private income", 500, "2026-12-01", "Work", self.other_user_id),
             {"source": "Changed", "amount": 600, "date": "2026-12-01", "category": "Work"}),
            ("expenses", ("name", "amount", "date", "category", "user_id"),
             ("Private expense", 50, "2026-12-01", "Food", self.other_user_id),
             {"name": "Changed", "amount": 60, "date": "2026-12-01", "category": "Food"}),
            ("budget", ("category", "amount", "month", "user_id"),
             ("Private budget", 300, "2026-12", self.other_user_id),
             {"category": "Changed", "amount": 350, "month": "2026-12"}),
        )
        other_ids = {}
        connection = sqlite3.connect(self.database_path)
        for resource, columns, values, _ in other_records:
            placeholders = ", ".join("?" for _ in columns)
            cursor = connection.execute(
                f"INSERT INTO {resource} ({', '.join(columns)}) VALUES ({placeholders})",
                values,
            )
            other_ids[resource] = cursor.lastrowid
        connection.commit()
        connection.close()

        headers = self.token_headers()
        for resource, _, _, payload in other_records:
            with self.subTest(resource=resource):
                visible = self.client.get(
                    f"/api/{resource}", headers=headers
                ).get_json()["data"]
                self.assertEqual(visible, [])

                record_id = other_ids[resource]
                updated = self.client.put(
                    f"/api/{resource}/{record_id}",
                    json=payload,
                    headers=headers,
                )
                deleted = self.client.delete(
                    f"/api/{resource}/{record_id}", headers=headers
                )
                self.assertEqual(updated.status_code, 404)
                self.assertEqual(deleted.status_code, 404)

        connection = sqlite3.connect(self.database_path)
        still_exists = connection.execute(
            "SELECT source FROM income WHERE id = ?", (other_ids["income"],)
        ).fetchone()
        connection.close()
        self.assertEqual(still_exists, ("Private income",))

    def test_expired_token_is_rejected(self):
        token = "known-expired-test-token"
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        connection = sqlite3.connect(self.database_path)
        connection.execute(
            "INSERT INTO api_tokens (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
            (token_hash, self.user_id, int(time.time()) - 1),
        )
        connection.commit()
        connection.close()

        response = self.client.get(
            "/api/income",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(response.status_code, 401)
        self.assertTrue(response.is_json)

    def test_exchange_rate_success_invalid_currency_and_service_failure(self):
        with self.client.session_transaction() as browser_session:
            browser_session["user_id"] = self.user_id

        with patch.object(application, "get_exchange_rate", return_value=1.5) as mocked:
            success = self.client.get("/api/exchange-rate?from=USD&to=PHP")
        self.assertEqual(success.status_code, 200)
        self.assertEqual(success.get_json()["rate"], 1.5)
        mocked.assert_called_once_with("USD", "PHP")

        invalid = self.client.get("/api/exchange-rate?from=XXX&to=PHP")
        self.assertEqual(invalid.status_code, 400)
        self.assertTrue(invalid.is_json)

        with patch.object(
            application,
            "get_exchange_rate",
            side_effect=application.CurrencyAPIError("offline"),
        ):
            unavailable = self.client.get("/api/exchange-rate?from=USD&to=PHP")
        self.assertEqual(unavailable.status_code, 503)
        self.assertTrue(unavailable.is_json)

    def test_identical_currencies_are_rejected_without_calling_service(self):
        with self.client.session_transaction() as browser_session:
            browser_session["user_id"] = self.user_id

        with patch.object(application, "get_exchange_rate") as mocked:
            response = self.client.get("/api/exchange-rate?from=USD&to=USD")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.get_json()["error"],
            "Source and target currencies are the same. Please select a different target currency.",
        )
        mocked.assert_not_called()

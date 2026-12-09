import csv
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as application


class ReportsAndBudgetFeatureTests(unittest.TestCase):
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
        application.create_table()
        connection = sqlite3.connect(self.database_path)
        connection.execute(
            "INSERT INTO users (name, email, password) VALUES (?, ?, ?)",
            ("Feature User", "feature@example.com", "unused"),
        )
        self.user_id = connection.execute(
            "SELECT id FROM users WHERE email = ?", ("feature@example.com",)
        ).fetchone()[0]
        connection.execute(
            "INSERT INTO users (name, email, password) VALUES (?, ?, ?)",
            ("Other User", "other-feature@example.com", "unused"),
        )
        self.other_user_id = connection.execute(
            "SELECT id FROM users WHERE email = ?", ("other-feature@example.com",)
        ).fetchone()[0]
        connection.commit()
        connection.close()
        self.original_secret_key = application.app.secret_key
        application.app.secret_key = "feature-test-secret"
        self.addCleanup(setattr, application.app, "secret_key", self.original_secret_key)
        self.client = application.app.test_client()
        with self.client.session_transaction() as session:
            session["user_id"] = self.user_id
            session["user_name"] = "Feature User"

    def test_csv_import_valid_invalid_and_duplicate_rows(self):
        content = (
            "source,amount,category,date\n"
            "Salary,1200,Salary,2026-05-01\n"
            "Bad amount,nope,Salary,2026-05-02\n"
            "Bad date,5,Salary,not-a-date\n"
            "Unsupported,5,Unlisted,2026-05-03\n"
            "Salary,1200,Salary,2026-05-01\n"
        )
        with patch("pipeline.run.log_stage") as log_stage:
            response = self.client.post(
                "/reports/import",
                data={
                    "transaction_type": "income",
                    "file": (io.BytesIO(content.encode()), "income.csv"),
                },
                content_type="multipart/form-data",
                follow_redirects=True,
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"1 imported, 4 rejected", response.data)
        self.assertIn(b"invalid amount", response.data)
        self.assertIn(b"date must use YYYY-MM-DD", response.data)
        self.assertIn(b"duplicate transaction", response.data)
        self.assertEqual(
            [call.args[0] for call in log_stage.call_args_list],
            ["Acquire", "Validate", "Clean", "Process", "Store"],
        )
        connection = sqlite3.connect(self.database_path)
        rows = connection.execute(
            "SELECT source, amount, user_id FROM income"
        ).fetchall()
        connection.close()
        self.assertEqual(rows, [("Salary", 1200.0, self.user_id)])

    def test_csv_import_expenses_uses_the_existing_pipeline(self):
        content = (
            "name,amount,category,date\n"
            "Groceries,42.50,Food & Dining,2026-05-04\n"
        )
        with patch("pipeline.run.log_stage") as log_stage:
            response = self.client.post(
                "/reports/import",
                data={
                    "transaction_type": "expenses",
                    "file": (io.BytesIO(content.encode()), "expenses.csv"),
                },
                content_type="multipart/form-data",
                follow_redirects=True,
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"1 imported, 0 rejected", response.data)
        self.assertEqual(
            [call.args[0] for call in log_stage.call_args_list],
            ["Acquire", "Validate", "Clean", "Process", "Store"],
        )
        connection = sqlite3.connect(self.database_path)
        row = connection.execute(
            "SELECT name, amount, user_id FROM expenses"
        ).fetchone()
        connection.close()
        self.assertEqual(row, ("Groceries", 42.5, self.user_id))

    def test_csv_export_contains_only_logged_in_users_records(self):
        connection = sqlite3.connect(self.database_path)
        connection.executemany(
            """INSERT INTO expenses (name, amount, category, date, user_id)
            VALUES (?, ?, ?, ?, ?)""",
            [
                ("Mine", 20, "Food & Dining", "2026-05-01", self.user_id),
                ("Private", 99, "Other", "2026-05-02", self.other_user_id),
            ],
        )
        connection.commit()
        connection.close()
        response = self.client.get("/reports/export/expenses")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response.content_type)
        rows = list(csv.reader(io.StringIO(response.get_data(as_text=True))))
        self.assertEqual(rows[0], ["name", "amount", "category", "date"])
        self.assertEqual(rows[1][0], "Mine")
        self.assertEqual(len(rows), 2)

    def test_overall_limit_warning_and_exceeded_threshold(self):
        month = "2026-05"
        connection = sqlite3.connect(self.database_path)
        connection.execute(
            """INSERT INTO expenses (name, amount, date, category, user_id)
            VALUES (?, ?, ?, ?, ?)""",
            ("Rent", 800, month + "-01", "Other", self.user_id),
        )
        connection.commit()
        connection.close()

        response = self.client.post(
            "/budget",
            data={"action": "overall_limit", "amount": "1000", "month": month},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"at least 80%", response.data)
        self.assertIn(b"80.0% used", response.data)

        connection = sqlite3.connect(self.database_path)
        connection.execute(
            """INSERT INTO expenses (name, amount, date, category, user_id)
            VALUES (?, ?, ?, ?, ?)""",
            ("Utilities", 250, month + "-02", "Utilities", self.user_id),
        )
        connection.commit()
        connection.close()
        response = self.client.get("/budget?month=" + month)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Budget limit exceeded.", response.data)
        self.assertIn(b"105.0% used", response.data)

    def test_invalid_csv_headers_are_rejected_without_writes(self):
        response = self.client.post(
            "/reports/import",
            data={
                "transaction_type": "expenses",
                "file": (io.BytesIO(b"name,amount,date\nItem,1,2026-05-01\n"), "bad.csv"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn(b"CSV columns must include", response.data)
        connection = sqlite3.connect(self.database_path)
        count = connection.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]
        connection.close()
        self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()

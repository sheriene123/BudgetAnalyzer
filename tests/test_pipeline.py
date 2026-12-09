
import importlib.util
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline.acquire import acquire_transaction
from pipeline.clean import clean_transaction, remove_duplicates
from pipeline.process import TransactionProcessor
from pipeline.run import run_batch_clean, run_pipeline
from pipeline.store import store_transaction
from pipeline.validate import TransactionError, validate_transaction


def make_database():
    connection = sqlite3.connect(":memory:")
    connection.executescript("""
        CREATE TABLE income (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            amount REAL NOT NULL,
            date TEXT NOT NULL,
            category TEXT NOT NULL,
            user_id INTEGER NOT NULL
        );
        CREATE TABLE expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            amount REAL NOT NULL,
            date TEXT NOT NULL,
            category TEXT NOT NULL,
            user_id INTEGER NOT NULL
        );
    """)
    return connection


class AcquireStageTests(unittest.TestCase):
    def test_acquires_transaction_values(self):
        result = acquire_transaction("Pay", 100.0, "Work", "2026-12-01")
        self.assertEqual(result, {
            "name": "Pay",
            "amount": 100.0,
            "category": "Work",
            "date": "2026-12-01",
        })

    def test_acquire_does_not_validate_invalid_values(self):
        # Validation is a later stage; acquire_transaction only packages inputs.
        result = acquire_transaction("", -1, "", "")
        self.assertEqual(result["amount"], -1)
        self.assertEqual(result["name"], "")

    def test_acquires_boundary_amount_zero_without_changing_it(self):
        result = acquire_transaction("Pay", 0, "Work", "2026-12-01")
        self.assertEqual(result["amount"], 0)


class ValidateStageTests(unittest.TestCase):
    def test_valid_transaction_is_returned(self):
        transaction = {
            "name": " Pay ",
            "amount": 20.0,
            "category": " Work ",
            "date": "2026-12-01",
        }
        self.assertIs(validate_transaction(transaction), transaction)

    def test_invalid_values_raise_transaction_error(self):
        invalid_transactions = (
            {"name": "", "amount": 2, "category": "Work", "date": "2026-12-01"},
            {"name": "Pay", "amount": "2", "category": "Work", "date": "2026-12-01"},
            {"name": "Pay", "amount": -1, "category": "Work", "date": "2026-12-01"},
            {"name": "Pay", "amount": 2, "category": "", "date": "2026-12-01"},
            {"name": "Pay", "amount": 2, "category": "Work", "date": ""},
        )
        for transaction in invalid_transactions:
            with self.subTest(transaction=transaction):
                with self.assertRaises(TransactionError):
                    validate_transaction(transaction)

    def test_zero_amount_is_rejected_at_boundary(self):
        transaction = {
            "name": "Pay",
            "amount": 0,
            "category": "Work",
            "date": "2026-12-01",
        }
        with self.assertRaises(TransactionError):
            validate_transaction(transaction)


class CleanStageTests(unittest.TestCase):
    def test_strips_surrounding_whitespace(self):
        transaction = {
            "name": "  Pay  ",
            "amount": 10.0,
            "category": " Work ",
            "date": " 2026-12-01 ",
        }
        result = clean_transaction(transaction)
        self.assertEqual(result, {
            "name": "Pay",
            "amount": 10.0,
            "category": "Work",
            "date": "2026-12-01",
        })

    def test_missing_required_key_raises_key_error(self):
        with self.assertRaises(KeyError):
            clean_transaction({"name": "Pay"})

    def test_empty_strings_remain_empty_at_boundary(self):
        transaction = {"name": "", "amount": 0, "category": "", "date": ""}
        self.assertEqual(clean_transaction(transaction), transaction)


class ProcessStageTests(unittest.TestCase):
    def setUp(self):
        self.processor = TransactionProcessor()

    def test_rounds_amount_to_two_decimal_places(self):
        transaction = {"name": "Pay", "amount": 12.345, "category": "Work", "date": "2026-12-01"}
        result = self.processor.process(transaction)
        self.assertEqual(result["amount"], 12.35)
        self.assertEqual(transaction["amount"], 12.345)

    def test_non_numeric_amount_raises_type_error(self):
        with self.assertRaises(TypeError):
            self.processor.process({"amount": "not-a-number"})

    def test_rounding_boundary_can_round_to_zero(self):
        result = self.processor.process({"amount": 0.004})
        self.assertEqual(result["amount"], 0.0)


class StoreStageTests(unittest.TestCase):
    def setUp(self):
        self.connection = make_database()
        self.addCleanup(self.connection.close)
        self.transaction = {
            "name": "Pay",
            "amount": 10.25,
            "category": "Work",
            "date": "2026-12-01",
        }

    def test_stores_income_and_expense_with_user_id(self):
        for table in ("income", "expenses"):
            with self.subTest(table=table):
                store_transaction(self.connection, table, self.transaction, 7)
                name_column = "source" if table == "income" else "name"
                row = self.connection.execute(
                    f"SELECT {name_column}, amount, date, category, user_id FROM {table}"
                ).fetchone()
                self.assertEqual(row, ("Pay", 10.25, "2026-12-01", "Work", 7))

    def test_invalid_table_raises_value_error(self):
        with self.assertRaises(ValueError):
            store_transaction(self.connection, "unknown", self.transaction, 7)

    def test_store_does_not_validate_zero_amount(self):
        boundary_transaction = dict(self.transaction, amount=0)
        store_transaction(self.connection, "income", boundary_transaction, 7)
        stored_amount = self.connection.execute(
            "SELECT amount FROM income"
        ).fetchone()[0]
        self.assertEqual(stored_amount, 0)


class PipelineRunnerTests(unittest.TestCase):
    def test_full_pipeline_runs_all_stages_and_stores(self):
        connection = make_database()
        self.addCleanup(connection.close)
        with patch("pipeline.run.log_stage"):
            result = run_pipeline(
                " Pay ", 2.345, " Work ", " 2026-12-01 ",
                connection, "income", 9
            )
        self.assertEqual(result["amount"], 2.35)
        self.assertEqual(
            connection.execute("SELECT source, amount, user_id FROM income").fetchone(),
            ("Pay", 2.35, 9),
        )

    def test_invalid_pipeline_input_raises_custom_exception(self):
        with patch("pipeline.run.log_stage"):
            with self.assertRaises(TransactionError):
                run_pipeline("", 1, "Work", "2026-12-01")

    def test_batch_clean_removes_duplicates(self):
        rows = [
            {"name": " Pay ", "amount": 1, "category": " Work ", "date": " 2026-12-01 "},
            {"name": "Pay", "amount": 1, "category": "Work", "date": "2026-12-01"},
        ]
        self.assertEqual(len(run_batch_clean(rows)), 1)
        self.assertEqual(len(remove_duplicates([])), 0)


class LegacyPipelineExceptionTests(unittest.TestCase):
    """The repository also contains a standalone pipeline.py beside the package."""

    @classmethod
    def setUpClass(cls):
        module_path = Path(__file__).resolve().parents[1] / "pipeline.py"
        spec = importlib.util.spec_from_file_location(
            "mybudget_standalone_pipeline", module_path
        )
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def test_legacy_custom_transaction_error_is_raised(self):
        with patch.object(self.module, "log_pipeline"):
            with self.assertRaises(self.module.TransactionError):
                self.module.run_pipeline("", 1, "Work", "2026-12-01")

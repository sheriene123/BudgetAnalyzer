import unittest

from app import Expense, Income, Transaction, recursive_sum


class TransactionClassTests(unittest.TestCase):
    def test_base_transaction_properties_and_record(self):
        transaction = Transaction("Item", 12.5, "Other", "2026-12-01")
        self.assertEqual(transaction.name, "Item")
        self.assertEqual(transaction.amount, 12.5)
        self.assertEqual(transaction.category, "Other")
        self.assertEqual(transaction.transaction_date, "2026-12-01")
        self.assertEqual(
            transaction.get_record(),
            ("Item", 12.5, "2026-12-01", "Transaction"),
        )

    def test_properties_are_read_only(self):
        transaction = Transaction("Item", 12.5, "Other", "2026-12-01")
        with self.assertRaises(AttributeError):
            transaction.amount = 20

    def test_income_inherits_base_behavior_and_overrides_type(self):
        transaction = Income("Salary", 100, "Work", "2026-12-01")
        self.assertIsInstance(transaction, Transaction)
        self.assertEqual(transaction.transaction_type(), "Income")
        self.assertEqual(
            transaction.get_record(),
            ("Salary", 100, "2026-12-01", "Income"),
        )

    def test_expense_inherits_base_behavior_and_overrides_type(self):
        transaction = Expense("Food", 20, "Meals", "2026-12-02")
        self.assertIsInstance(transaction, Transaction)
        self.assertEqual(transaction.transaction_type(), "Expense")
        self.assertEqual(
            transaction.get_record(),
            ("Food", 20, "2026-12-02", "Expense"),
        )


class RecursiveSumTests(unittest.TestCase):
    def test_sums_multiple_values(self):
        self.assertEqual(recursive_sum([2, 3.5, 4]), 9.5)

    def test_empty_list_is_zero(self):
        self.assertEqual(recursive_sum([]), 0)

    def test_index_at_list_length_is_zero(self):
        self.assertEqual(recursive_sum([10, 20], 2), 0)

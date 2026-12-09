
# Stage 2: Validate

class TransactionError(Exception):
    pass


def validate_transaction(transaction):

    if not isinstance(transaction["name"], str) or not transaction["name"].strip():
        raise TransactionError("Name is required.")

    if not isinstance(transaction["amount"], (int, float)):
        raise TransactionError("Amount must be a number.")

    if transaction["amount"] <= 0:
        raise TransactionError("Amount must be greater than zero.")

    if not isinstance(transaction["category"], str) or not transaction["category"].strip():
        raise TransactionError("Category is required.")

    if not isinstance(transaction["date"], str) or not transaction["date"].strip():
        raise TransactionError("Date is required.")

    return transaction

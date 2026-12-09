
# Pipeline Runner

import time

from .acquire import acquire_transaction
from .validate import validate_transaction
from .clean import clean_transaction, remove_duplicates
from .process import TransactionProcessor
from .store import store_transaction
from .pipeline_logger import log_stage
from .validate import TransactionError


def run_pipeline(name, amount, category, transaction_date,
                 connection=None, table=None, user_id=None):

    records_in = 1

    # Stage 1: Acquire
    start = time.perf_counter()

    try:
        transaction = acquire_transaction(
            name, amount, category, transaction_date
        )

        log_stage(
            "Acquire", records_in, 1, "SUCCESS",
            "Transaction acquired",
            time.perf_counter() - start
        )

    except Exception as error:
        log_stage(
            "Acquire", records_in, 0, "FAILED",
            str(error), time.perf_counter() - start
        )
        raise

    # Stage 2: Validate
    start = time.perf_counter()

    try:
        validate_transaction(transaction)

        log_stage(
            "Validate", 1, 1, "SUCCESS",
            "Transaction validated",
            time.perf_counter() - start
        )

    except (TransactionError, ValueError, TypeError) as error:
        log_stage(
            "Validate", 1, 0, "FAILED",
            str(error), time.perf_counter() - start
        )
        raise

    # Stage 3: Clean
    start = time.perf_counter()

    try:
        transaction = clean_transaction(transaction)

        log_stage(
            "Clean", 1, 1, "SUCCESS",
            "Transaction cleaned",
            time.perf_counter() - start
        )

    except Exception as error:
        log_stage(
            "Clean", 1, 0, "FAILED",
            str(error), time.perf_counter() - start
        )
        raise

    # Stage 4: Process
    start = time.perf_counter()

    try:
        processor = TransactionProcessor()
        transaction = processor.process(transaction)

        log_stage(
            "Process", 1, 1, "SUCCESS",
            "Transaction processed",
            time.perf_counter() - start
        )

    except Exception as error:
        log_stage(
            "Process", 1, 0, "FAILED",
            str(error), time.perf_counter() - start
        )
        raise

    # Stage 5: Store
    if connection is not None and table is not None and user_id is not None:

        start = time.perf_counter()

        try:
            store_transaction(
                connection, table, transaction, user_id
            )

            log_stage(
                "Store", 1, 1, "SUCCESS",
                "Transaction saved to database",
                time.perf_counter() - start
            )

        except Exception as error:
            connection.rollback()

            log_stage(
                "Store", 1, 0, "FAILED",
                str(error), time.perf_counter() - start
            )
            raise

    return transaction


# Batch Processing - Remove Duplicate Transactions

def run_batch_clean(transactions):

    cleaned_transactions = []

    for transaction in transactions:
        cleaned = clean_transaction(transaction)
        cleaned_transactions.append(cleaned)

    unique_transactions = remove_duplicates(cleaned_transactions)

    return unique_transactions

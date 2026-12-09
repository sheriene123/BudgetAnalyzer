
# Processing Pipeline

from datetime import datetime


# Custom Exception
class TransactionError(Exception):
    pass


# File Handling - Pipeline Logging
def log_pipeline(stage, records_in, records_out, status, message=""):

    with open("pipeline_logs.txt", "a") as file:

        log_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        file.write(
            f"[{log_time}] "
            f"Stage: {stage} | "
            f"Records In: {records_in} | "
            f"Records Out: {records_out} | "
            f"Status: {status} | "
            f"Message: {message}\n"
        )


# Stage 1: Clean / Preprocess
def clean_transaction(name, amount, category, transaction_date):

    cleaned_name = name.strip() if name else ""
    cleaned_category = category.strip() if category else ""
    cleaned_date = transaction_date.strip() if transaction_date else ""

    return {
        "name": cleaned_name,
        "amount": amount,
        "category": cleaned_category,
        "date": cleaned_date
    }


# Stage 2: Validate
def validate_transaction(name, amount, category, transaction_date):

    if not name:
        raise TransactionError("Name is required.")

    if amount <= 0:
        raise TransactionError("Amount must be greater than zero.")

    if not category:
        raise TransactionError("Category is required.")

    if not transaction_date:
        raise TransactionError("Date is required.")

    return True


# Pipeline Runner
def run_pipeline(name, amount, category, transaction_date):

    try:

        # Stage 1: Clean
        transaction = clean_transaction(
            name,
            amount,
            category,
            transaction_date
        )

        log_pipeline(
            "Clean",
            1,
            1,
            "SUCCESS",
            "Transaction cleaned successfully"
        )

        # Stage 2: Validate
        validate_transaction(
            transaction["name"],
            transaction["amount"],
            transaction["category"],
            transaction["date"]
        )

        log_pipeline(
            "Validate",
            1,
            1,
            "SUCCESS",
            "Transaction validated successfully"
        )

        # Stage 3: Process
        log_pipeline(
            "Process",
            1,
            1,
            "SUCCESS",
            "Transaction processed successfully"
        )

        return transaction

    except (TransactionError, ValueError, TypeError) as error:

        log_pipeline(
            "Pipeline",
            1,
            0,
            "FAILED",
            str(error)
        )

        raise


# Backward Compatibility
def process_transaction(name, amount, category, transaction_date):

    return run_pipeline(
        name,
        amount,
        category,
        transaction_date
    )


# File Handling - Read Pipeline Logs
def read_pipeline_logs():

    try:
        with open("pipeline_logs.txt", "r") as file:
            logs = file.readlines()

        return logs

    except FileNotFoundError:
        return ["No pipeline logs found."]

    except OSError:
        return ["Unable to read pipeline logs."]

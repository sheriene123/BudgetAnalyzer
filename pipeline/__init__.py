
# Pipeline Package

from .run import run_pipeline, TransactionError
from .pipeline_logger import log_stage


# Backward Compatibility
def process_transaction(name, amount, category, transaction_date,
                        connection=None, table=None, user_id=None):

    return run_pipeline(
        name,
        amount,
        category,
        transaction_date,
        connection,
        table,
        user_id
    )


def log_pipeline(stage, records_in, records_out, status, message=""):

    log_stage(
        stage,
        records_in,
        records_out,
        status,
        message
    )


def read_pipeline_logs():

    try:
        with open("pipeline_logs.txt", "r") as file:
            return file.readlines()

    except FileNotFoundError:
        return ["No pipeline logs found."]

    except OSError:
        return ["Unable to read pipeline logs."]

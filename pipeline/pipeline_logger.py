# Pipeline Stage Logging

from datetime import datetime


def log_stage(stage, records_in, records_out, status, message="", runtime=0):

    with open("pipeline_logs.txt", "a") as file:

        log_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        file.write(
            f"[{log_time}] "
            f"Stage: {stage} | "
            f"Records In: {records_in} | "
            f"Records Out: {records_out} | "
            f"Status: {status} | "
            f"Runtime: {runtime:.4f}s | "
            f"Message: {message}\n"
        )
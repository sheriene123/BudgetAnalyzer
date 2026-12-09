# MyBudget Transaction Processing Pipeline

## 1. Introduction

MyBudget uses a five-stage transaction pipeline for the website's Income and Expenses add forms. It acquires the submitted fields, validates and cleans them, processes the transaction, and stores the result in SQLite. The pipeline also logs stage outcomes.

This document describes the website pipeline only. REST API Income, Expenses, and Budget CRUD operations use direct database queries and do not pass through these stages.

## 2. Pipeline Flowchart

The flowchart shows the add path for a website Income or Expense transaction. Validation or other stage errors are logged and raised; storage only occurs when the pipeline is called with a database connection, table, and user ID, as it is for website additions.

```mermaid
flowchart LR
    A[Income or Expense form] --> B[Acquire]
    B -->|Error| X[Log failed stage and raise error]
    B --> C[Validate]
    C -->|Invalid| X
    C -->|Valid| D[Clean]
    D -->|Error| X
    D --> E[Process]
    E -->|Error| X
    E --> F[Store for website additions]
    F -->|Error| X
    F --> G[(SQLite database)]
```

## 3. Pipeline Stages

1. **Acquire** — Packages the submitted name/source, amount, category, and date into a transaction dictionary.
2. **Validate** — Checks that the name, category, and date are non-empty strings and the amount is numeric and greater than zero. Invalid values raise `TransactionError`.
3. **Clean** — Trims surrounding whitespace from the name, category, and date. `clean.py` also provides duplicate removal for batch cleaning.
4. **Process** — `TransactionProcessor` copies the transaction and rounds its amount to two decimal places.
5. **Store** — Inserts the processed Income or Expense and its `user_id` into the corresponding SQLite table, then commits. The runner performs this stage when passed a connection, table, and user ID.

## 4. Python Files Used

The active pipeline is the `pipeline/` package:

| File | Responsibility |
|---|---|
| `pipeline/acquire.py` | Builds a transaction dictionary from the supplied values. |
| `pipeline/validate.py` | Validates transaction fields and defines `TransactionError`. |
| `pipeline/clean.py` | Trims transaction text and removes duplicate transactions. |
| `pipeline/process.py` | Defines `TransactionProcessor` and rounds amounts. |
| `pipeline/store.py` | Inserts Income or Expense records into SQLite. |
| `pipeline/run.py` | Executes and logs stages; also defines `run_batch_clean()`. |
| `pipeline/pipeline_logger.py` | Appends stage log entries to `pipeline_logs.txt`. |
| `pipeline/__init__.py` | Exposes `process_transaction()`, `run_pipeline`, logging helpers, and log reading to the Flask application. |

`app.py` calls the package's `process_transaction()` for website transaction additions and edits.

## 5. Pipeline Execution

For a website addition, `process_transaction()` calls `run_pipeline()`. The runner performs Acquire, Validate, Clean, and Process in order. When called with the website database connection, table name, and current user ID, it then stores the transaction and commits it.

If a stage raises an error, the runner logs the failed stage where handled and re-raises the error for the website route to handle. A failure in Store triggers a database rollback.

`run_batch_clean(transactions)` cleans each supplied transaction and uses `remove_duplicates()` to return a list with duplicate transaction tuples removed. This helper is separate from the individual form submission flow.

## 6. Pipeline Logging

`pipeline/pipeline_logger.py` appends entries to `pipeline_logs.txt` in the application's current working directory. Pipeline stage entries contain a timestamp, stage name, records in/out, status, runtime, and message. The application reads the log through its Pipeline Logs page (`/pipeline-logs`).

The application also records Income and Expense delete actions and edit outcomes using the pipeline logging helper. These direct edit/delete database operations are logged, but they do not execute the five processing stages.

## 7. Transaction Operations

- **Add Income or Expense (website):** Uses Acquire, Validate, Clean, Process, and Store.
- **Edit Income or Expense (website):** Calls `process_transaction()` to validate, clean, and process the submitted values, then directly updates the existing row. It does not call Store.
- **Delete Income or Expense (website):** Directly deletes the selected user's row and records the operation in the pipeline log.
- **Read records:** Reads from SQLite directly.
- **REST API:** Income, Expenses, and Budget CRUD endpoints use direct database queries and do not call `process_transaction()` or `run_pipeline()`.

## 8. Current Implementation

The implemented pipeline stages are Acquire, Validate, Clean, Process, and Store. There is no Model, Serve, or Visualize stage in this transaction pipeline. Batch cleaning and duplicate removal are provided by `run_batch_clean()`; the website's individual add/edit form flow does not use that batch helper.

![Diagram](mermaid-diagram-2026-12-08-161655.png)

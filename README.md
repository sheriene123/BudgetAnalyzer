# MyBudget – Personal Budget and Expense Analyzer

## Project Description

MyBudget is a Flask web application for managing personal income, expenses, and monthly budgets. It stores application data in SQLite and provides a dashboard, reports, a currency converter, and an authenticated REST API.

## Features

- User registration, login, profile management, and website session authentication
- Dashboard with income, expenses, balance, and transaction summaries
- Add, view, edit, and delete income and expense records
- Monthly budget management
- Reports with monthly and category summaries
- Currency conversion through the Frankfurter API
- Pipeline activity logging and a Pipeline Logs page
- Bearer-token authentication for the Income, Expenses, and Budget REST API
- Per-user data access for website records and REST API operations

## Technologies Used

- Python and Flask
- SQLite
- HTML, CSS, and JavaScript
- `requests` for the Frankfurter currency-rate service

The project does not currently include a `requirements.txt` or other dependency lock file. Flask and `requests` are the external Python packages imported by the application; the other imports used by the backend are part of Python's standard library.

## Project Structure

```text
.
├── app.py                    # Flask routes and application logic
├── budget.db                 # SQLite database (created/updated at startup)
├── pipeline/                 # Transaction processing pipeline package
├── pipeline.py               # Standalone module alongside the pipeline package
├── pipeline_logs.txt         # Pipeline activity log (created/appended at runtime)
├── services/
│   └── currency_service.py   # Frankfurter API client
├── static/
│   └── style.css
├── templates/                # HTML pages
├── PIPELINE.md               # Transaction pipeline documentation
└── README.md
```

## Installation and Setup

1. Install Python 3.
2. Open a terminal in the project directory.
3. (Recommended) Create and activate a virtual environment:

   ```bash
   python -m venv .venv
   ```

   Windows PowerShell:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

   macOS/Linux:

   ```bash
   source .venv/bin/activate
   ```

4. Install the external packages used by the application:

   ```bash
   python -m pip install Flask requests
   ```

## Database Setup

The application uses `budget.db` in the project directory. On startup, `create_table()` creates any missing tables and applies the existing `user_id` and API-token table setup. Keep this file in the project directory so the application connects to the intended database.

## How to Run the Application

From the project directory, run:

```bash
python app.py
```

The Flask development server listens on port `5001`. Open `http://127.0.0.1:5001` in a browser. The website requires registration or login.

For a stable Flask session signing key across restarts, set `FLASK_SECRET_KEY` in the environment before starting the application. If it is not set, the application generates a random key at startup, so existing browser sessions will not remain valid after a restart.

## REST API Documentation

The REST API is separate from the website's HTML routes. Obtain an API token by submitting the existing account's email and password as JSON:

```http
POST /api/auth/login
Content-Type: application/json

{
  "email": "you@example.com",
  "password": "your-password"
}
```

On success, the API returns HTTP `200` with a token. The token is generated randomly, its hash is stored in SQLite, and it expires after 12 hours. Do not share or commit the token.

```json
{
  "success": true,
  "message": "Authentication successful",
  "token": "generated_token",
  "expires_in": 43200
}
```

Send it on each protected request:

```http
Authorization: Bearer <token>
```

### Endpoints and JSON fields

| Resource | Method and path | Required JSON fields for POST/PUT |
|---|---|---|
| Income | `GET /api/income` | — |
| Income | `POST /api/income` | `source`, `amount`, `date`, `category` |
| Income | `PUT /api/income/<record_id>` | `source`, `amount`, `date`, `category` |
| Income | `DELETE /api/income/<record_id>` | — |
| Expenses | `GET /api/expenses` | — |
| Expenses | `POST /api/expenses` | `name`, `amount`, `date`, `category` |
| Expenses | `PUT /api/expenses/<record_id>` | `name`, `amount`, `date`, `category` |
| Expenses | `DELETE /api/expenses/<record_id>` | — |
| Budget | `GET /api/budget` | — |
| Budget | `POST /api/budget` | `category`, `amount`, `month` |
| Budget | `PUT /api/budget/<record_id>` | `category`, `amount`, `month` |
| Budget | `DELETE /api/budget/<record_id>` | — |

Amounts must be finite numbers greater than zero. Text fields must be non-empty strings. Dates use `YYYY-MM-DD`; budget months use `YYYY-MM`. POST and PUT require all listed fields. For example:

```json
{
  "source": "Salary",
  "amount": 1500,
  "date": "2026-12-01",
  "category": "Work"
}
```

### Responses and status codes

- GET: HTTP `200`, with `success` and a `data` array of the authenticated user's records.
- POST: HTTP `201`, with `success` and the created record in `data`.
- PUT: HTTP `200`, with `success` and the updated record in `data`.
- DELETE: HTTP `200`, with `success`, a message, and the deleted record ID.
- Missing, invalid, or expired Bearer token: HTTP `401`, `{"error":"Authentication required."}`.
- Missing/invalid input: HTTP `400`, with an `error` message.
- Record not found or not owned by the authenticated user: HTTP `404`, with `{"error":"Record not found."}`.
- Database or unexpected server error in a CRUD endpoint: HTTP `500`, with a JSON error response.
- Login with missing JSON credentials: HTTP `400`; incorrect credentials: HTTP `401`.

Example GET response:

```json
{
  "success": true,
  "data": [
    {
      "id": 1,
      "source": "Salary",
      "amount": 1500.0,
      "date": "2026-12-01",
      "category": "Work"
    }
  ]
}
```

The API CRUD endpoints use direct database queries; they are not integrated with the transaction processing pipeline. The currency-rate endpoint is `GET /api/exchange-rate?from=USD&to=PHP`; it accepts PHP, USD, EUR, JPY, and GBP, and returns HTTP `400` for invalid currencies or `503` if the external service is unavailable.

## Transaction Processing Pipeline

The website's Income and Expenses add operations use five stages: Acquire, Validate, Clean, Process, and Store. Editing uses `process_transaction()` before updating the record; deleting performs a direct database delete and writes a pipeline log entry. Batch cleaning and duplicate removal are available through `run_batch_clean()`.

REST API CRUD requests do not use this pipeline. See [`PIPELINE.md`](PIPELINE.md) for its flow and implementation details.

## External API Integration

The currency converter calls the Frankfurter API through `services/currency_service.py`. The service requests an exchange rate, uses a five-second request timeout, and caches up to 50 currency-pair results in memory.

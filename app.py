
from flask import Flask, render_template, request, redirect, session, flash, url_for, jsonify, g, make_response, send_file
import csv
import io
import sqlite3
import os
from datetime import date, timedelta
import math
import hashlib
import secrets
import time
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from pipeline import process_transaction, TransactionError, read_pipeline_logs, log_pipeline
from services.currency_service import get_exchange_rate, CurrencyAPIError


INCOME_CATEGORIES = {"Salary", "Allowance", "Freelance", "Business", "Other"}
EXPENSE_CATEGORIES = {
    "Food & Dining", "Transportation", "Utilities", "Shopping",
    "Education", "Health", "Other"
}
MAX_CSV_BYTES = 2 * 1024 * 1024


app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY")


# OOP: TRANSACTION CLASS

class Transaction:

    def __init__(self, name, amount, category, transaction_date):
        self.__name = name
        self.__amount = amount
        self.__category = category
        self.__transaction_date = transaction_date

    # Encapsulation using properties
    @property
    def name(self):
        return self.__name

    @property
    def amount(self):
        return self.__amount

    @property
    def category(self):
        return self.__category

    @property
    def transaction_date(self):
        return self.__transaction_date

    def transaction_type(self):
        return "Transaction"

    def get_record(self):
        return (
            self.name,
            self.amount,
            self.transaction_date,
            self.transaction_type()
        )


# Inheritance
class Income(Transaction):

    def transaction_type(self):
        return "Income"


class Expense(Transaction):

    def transaction_type(self):
        return "Expense"

# RECURSION

def recursive_sum(amounts, index=0):

    if index >= len(amounts):
        return 0

    return amounts[index] + recursive_sum(amounts, index + 1)

# LOGIN PROTECTION
@app.before_request
def require_login():

    allowed_pages = ["login", "register", "ui_comparison", "static"]

    if request.endpoint in allowed_pages:
        return

    if "user_id" not in session:
        if request.path.startswith("/api/"):
            if request.endpoint in {
                "api_login", "api_income", "api_expenses", "api_budget"
            }:
                return
            return jsonify({"error": "Authentication required."}), 401
        return redirect(url_for("login"))


# DATABASE CONNECTION----------------------------------------


def connect_db():
    return sqlite3.connect("budget.db")


def create_table():

    conn = connect_db()

    # Users Table
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL
        )
    """)

    # API credentials are stored only as SHA-256 hashes, never in plaintext.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS api_tokens (
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    # Income Table
    conn.execute("""
        CREATE TABLE IF NOT EXISTS income (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            amount REAL NOT NULL,
            date TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Other'
        )
    """)

    columns = conn.execute(
        "PRAGMA table_info(income)"
    ).fetchall()

    column_names = [column[1] for column in columns]

    if "category" not in column_names:
        conn.execute("""
            ALTER TABLE income
            ADD COLUMN category TEXT NOT NULL DEFAULT 'Other'
        """)

    # Expenses Table
    conn.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            amount REAL NOT NULL,
            date TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Other'
        )
    """)

    columns = conn.execute(
        "PRAGMA table_info(expenses)"
    ).fetchall()

    column_names = [column[1] for column in columns]

    if "category" not in column_names:
        conn.execute("""
            ALTER TABLE expenses
            ADD COLUMN category TEXT NOT NULL DEFAULT 'Other'
        """)

    # Budget Table
    conn.execute("""
        CREATE TABLE IF NOT EXISTS budget (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            amount REAL NOT NULL,
            month TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS monthly_limits (
            user_id INTEGER NOT NULL,
            month TEXT NOT NULL,
            amount REAL NOT NULL,
            PRIMARY KEY (user_id, month),
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    # Add user_id to existing tables if missing
    tables = ["income", "expenses", "budget"]

    for table in tables:

        columns = conn.execute(
            f"PRAGMA table_info({table})"
        ).fetchall()

        column_names = [column[1] for column in columns]

        if "user_id" not in column_names:
            conn.execute(
                f"ALTER TABLE {table} ADD COLUMN user_id INTEGER"
            )

    conn.commit()
    conn.close()

# REGISTER------------------------------------


@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        name = request.form["name"].strip()
        email = request.form["email"].strip()
        password = request.form["password"]

        if not name or not email or not password:
            flash("Please complete all fields.")
            return redirect("/register")

        conn = connect_db()

        existing_user = conn.execute(
            "SELECT id FROM users WHERE email = ?",
            (email,)
        ).fetchone()

        if existing_user:
            conn.close()
            flash("Email is already registered.")
            return redirect("/register")

        # Check if this is the first account
        user_count = conn.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

        password_hash = generate_password_hash(password)

        cursor = conn.execute(
            """INSERT INTO users (name, email, password)
            VALUES (?, ?, ?)""",
            (name, email, password_hash)
        )

        user_id = cursor.lastrowid

        # Assign old records to the first account
        if user_count == 0:

            for table in ["income", "expenses", "budget"]:
                conn.execute(
                    f"UPDATE {table} SET user_id = ? WHERE user_id IS NULL",
                    (user_id,)
                )

        conn.commit()
        conn.close()

        session["user_id"] = user_id
        session["user_name"] = name

        return redirect("/")

    return render_template("register.html")

# LOGIN--------------------------------------

@app.route("/ui-comparison")
def ui_comparison():
    return render_template("ui_comparison.html")


@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form["email"].strip()
        password = request.form["password"]

        conn = connect_db()

        user = conn.execute(
            "SELECT * FROM users WHERE email = ?",
            (email,)
        ).fetchone()

        conn.close()

        if user and check_password_hash(user[3], password):

            session.clear()
            session["user_id"] = user[0]
            session["user_name"] = user[1]

            return redirect("/")

        flash("Invalid email or password.")
        return redirect("/login")

    return render_template("login.html")


# LOGOUT------------------------------------------------------

@app.route("/logout")
def logout():

    session.clear()

    return redirect(url_for("login"))


# PROFILE------------------------------------------------------------

@app.route("/profile", methods=["GET", "POST"])
def profile():

    conn = connect_db()
    user_id = session["user_id"]

    if request.method == "POST":

        name = request.form["name"].strip()
        email = request.form["email"].strip()
        current_password = request.form["current_password"]
        new_password = request.form["new_password"]
        confirm_password = request.form["confirm_password"]

        if not name or not email:
            conn.close()
            flash("Please complete all fields.")
            return redirect("/profile")

        user = conn.execute(
            "SELECT * FROM users WHERE id = ?",
            (user_id,)
        ).fetchone()

        existing_user = conn.execute(
            "SELECT id FROM users WHERE email = ? AND id != ?",
            (email, user_id)
        ).fetchone()

        if existing_user:
            conn.close()
            flash("Email is already registered.")
            return redirect("/profile")

        # Update password if a new password is entered
        if new_password or confirm_password:

            if not check_password_hash(user[3], current_password):
                conn.close()
                flash("Current password is incorrect.")
                return redirect("/profile")

            if new_password != confirm_password:
                conn.close()
                flash("New passwords do not match.")
                return redirect("/profile")

            if len(new_password) < 8:
                conn.close()
                flash("Password must be at least 8 characters.")
                return redirect("/profile")

            password_hash = generate_password_hash(new_password)

            conn.execute(
                """UPDATE users
                SET name = ?, email = ?, password = ?
                WHERE id = ?""",
                (name, email, password_hash, user_id)
            )

        else:

            conn.execute(
                """UPDATE users
                SET name = ?, email = ?
                WHERE id = ?""",
                (name, email, user_id)
            )

        conn.commit()
        session["user_name"] = name
        flash("Profile updated successfully.")

    user = conn.execute(
        "SELECT name, email FROM users WHERE id = ?",
        (user_id,)
    ).fetchone()

    conn.close()

    return render_template("profile.html", user=user)

# DASHBOARD---------------------------------------------

@app.route("/")
def dashboard():

    conn = connect_db()
    user_id = session["user_id"]

    # Total Income using Recursion
    income_amounts = conn.execute(
        "SELECT amount FROM income WHERE user_id = ?",
        (user_id,)
    ).fetchall()

    total_income = recursive_sum(
        [item[0] for item in income_amounts]
    )

    # Total Expenses using Recursion
    expense_amounts = conn.execute(
        "SELECT amount FROM expenses WHERE user_id = ?",
        (user_id,)
    ).fetchall()

    total_expenses = recursive_sum(
        [item[0] for item in expense_amounts]
    )

    balance = total_income - total_expenses

    # Monthly Data for the Last 6 Months
    today = date.today()
    months = []

    year = today.year
    month = today.month

    for i in range(6):

        months.append(f"{year}-{month:02d}")

        month -= 1

        if month == 0:
            month = 12
            year -= 1

    months.reverse()

    income_data = conn.execute("""
        SELECT substr(date, 1, 7), SUM(amount)
        FROM income
        WHERE user_id = ?
        GROUP BY substr(date, 1, 7)
    """, (user_id,)).fetchall()

    expense_data = conn.execute("""
        SELECT substr(date, 1, 7), SUM(amount)
        FROM expenses
        WHERE user_id = ?
        GROUP BY substr(date, 1, 7)
    """, (user_id,)).fetchall()

    income_dict = dict(income_data)
    expense_dict = dict(expense_data)

    chart_labels = [
        date(int(m[:4]), int(m[5:7]), 1).strftime("%b")
        for m in months
    ]

    monthly_income = [
        income_dict.get(m, 0) or 0 for m in months
    ]

    monthly_expenses = [
        expense_dict.get(m, 0) or 0 for m in months
    ]

    # Expense Breakdown by Name
    expense_breakdown = conn.execute("""
        SELECT name, SUM(amount)
        FROM expenses
        WHERE user_id = ?
        GROUP BY name
    """, (user_id,)).fetchall()

    expense_names = [item[0] for item in expense_breakdown]
    expense_amounts = [item[1] for item in expense_breakdown]

    # Recent Transactions
    recent_income = conn.execute(
        """SELECT source, amount, date, category
        FROM income WHERE user_id = ?""",
        (user_id,)
    ).fetchall()

    recent_expenses = conn.execute(
        """SELECT name, amount, date, category
        FROM expenses WHERE user_id = ?""",
        (user_id,)
    ).fetchall()

    recent_transactions = []

    # OOP Objects: Income
    for item in recent_income:

        transaction = Income(
            item[0],
            item[1],
            item[3],
            item[2]
        )

        recent_transactions.append(
            transaction.get_record()
        )

    # OOP Objects: Expense
    for item in recent_expenses:

        transaction = Expense(
            item[0],
            item[1],
            item[3],
            item[2]
        )

        recent_transactions.append(
            transaction.get_record()
        )

    recent_transactions.sort(
        key=lambda x: x[2], reverse=True
    )

    recent_transactions = recent_transactions[:5]

    conn.close()

    return render_template(
        "index.html",
        total_income=total_income,
        total_expenses=total_expenses,
        balance=balance,
        recent_transactions=recent_transactions,
        chart_labels=chart_labels,
        monthly_income=monthly_income,
        monthly_expenses=monthly_expenses,
        expense_names=expense_names,
        expense_amounts=expense_amounts
    )

# INCOME----------------------------------------------------------------
@app.route("/income", methods=["GET", "POST"])
def income():

    conn = connect_db()
    user_id = session["user_id"]

    current_month = date.today().strftime("%Y-%m")
    selected_month = request.args.get("month", current_month)

    # Add Income using Complete Processing Pipeline
    if request.method == "POST":

        try:
            source = request.form["source"]
            amount = float(request.form["amount"])
            category = request.form["category"]
            transaction_date = request.form["date"]

            # Acquire, Validate, Clean, Process, and Store
            transaction = process_transaction(
                source,
                amount,
                category,
                transaction_date,
                connection=conn,
                table="income",
                user_id=user_id
            )

            flash("Income added successfully.")

        except (TransactionError, ValueError, TypeError) as error:
            flash(str(error))

        except sqlite3.Error as error:
            conn.rollback()

            log_pipeline(
                "Store",
                1,
                0,
                "FAILED",
                str(error)
            )

            flash("Unable to save income. Please try again.")

        finally:
            conn.close()

        return redirect("/income")

    # Display Income Records
    records = conn.execute(
        """SELECT * FROM income
        WHERE user_id = ? AND substr(date, 1, 7) = ?
        ORDER BY date DESC""",
        (user_id, selected_month)
    ).fetchall()

    conn.close()

    month_label = date(
        int(selected_month[:4]),
        int(selected_month[5:7]),
        1
    ).strftime("%B %Y")

    return render_template(
        "income.html",
        records=records,
        selected_month=selected_month,
        month_label=month_label
    )


# DELETE INCOME
@app.route("/delete_income/<int:income_id>", methods=["POST"])
def delete_income(income_id):

    conn = connect_db()
    user_id = session["user_id"]

    try:
        cursor = conn.execute(
            """DELETE FROM income
            WHERE id = ? AND user_id = ?""",
            (income_id, user_id)
        )

        if cursor.rowcount == 0:

            log_pipeline(
                "Delete",
                1,
                0,
                "FAILED",
                "Income record not found"
            )

            flash("Income record not found.")

        else:

            conn.commit()

            log_pipeline(
                "Delete",
                1,
                1,
                "SUCCESS",
                "Income deleted successfully"
            )

            flash("Income deleted successfully.")

    except sqlite3.Error as error:

        conn.rollback()

        log_pipeline(
            "Delete",
            1,
            0,
            "FAILED",
            str(error)
        )

        flash("Unable to delete income.")

    finally:
        conn.close()

    return redirect("/income")


# EDIT INCOME
@app.route("/edit_income/<int:income_id>", methods=["POST"])
def edit_income(income_id):

    conn = connect_db()
    user_id = session["user_id"]

    try:
        source = request.form["source"]
        amount = float(request.form["amount"])
        category = request.form["category"]
        transaction_date = request.form["date"]

        # Clean, Validate, and Process
        transaction = process_transaction(
            source,
            amount,
            category,
            transaction_date
        )

        cursor = conn.execute(
            """UPDATE income
            SET source = ?, amount = ?, category = ?, date = ?
            WHERE id = ? AND user_id = ?""",
            (
                transaction["name"],
                transaction["amount"],
                transaction["category"],
                transaction["date"],
                income_id,
                user_id
            )
        )

        if cursor.rowcount == 0:

            log_pipeline(
                "Update",
                1,
                0,
                "FAILED",
                "Income record not found"
            )

            flash("Income record not found.")

        else:

            conn.commit()

            log_pipeline(
                "Update",
                1,
                1,
                "SUCCESS",
                "Income updated successfully"
            )

            flash("Income updated successfully.")

    except (TransactionError, ValueError, TypeError) as error:
        flash(str(error))

    except sqlite3.Error as error:

        conn.rollback()

        log_pipeline(
            "Update",
            1,
            0,
            "FAILED",
            str(error)
        )

        flash("Unable to update income.")

    finally:
        conn.close()

    return redirect("/income")



# EXPENSES--------------------------------------------------------------------
def monthly_spending_status(connection, user_id, month):
    limit_row = connection.execute(
        """SELECT amount FROM monthly_limits
        WHERE user_id = ? AND month = ?""",
        (user_id, month)
    ).fetchone()
    limit = float(limit_row[0]) if limit_row else 0.0

    spent_row = connection.execute(
        """SELECT SUM(amount) FROM expenses
        WHERE user_id = ? AND substr(date, 1, 7) = ?""",
        (user_id, month)
    ).fetchone()
    spent = float(spent_row[0] or 0)
    remaining = limit - spent
    percentage = (spent / limit * 100) if limit else 0.0

    return {
        "month": month,
        "limit": limit,
        "spent": spent,
        "remaining": remaining,
        "percentage": percentage,
        "warning": limit > 0 and percentage >= 80 and percentage < 100,
        "exceeded": limit > 0 and percentage >= 100
    }


@app.route("/expenses/budget-preview")
def expense_budget_preview():
    month = request.args.get("month", "")
    try:
        if (
            len(month) != 7
            or date.fromisoformat(month + "-01").strftime("%Y-%m") != month
        ):
            raise ValueError()
    except ValueError:
        return jsonify({"error": "Choose a valid expense month."}), 400

    conn = connect_db()
    try:
        status = monthly_spending_status(conn, session["user_id"], month)
        return jsonify(status)
    finally:
        conn.close()


@app.route("/expenses", methods=["GET", "POST"])
def expenses():

    conn = connect_db()
    user_id = session["user_id"]

    current_month = date.today().strftime("%Y-%m")
    selected_month = request.args.get("month", current_month)

    # Add Expense using Complete Processing Pipeline
    if request.method == "POST":

        try:
            name = request.form["name"]
            amount = float(request.form["amount"])
            category = request.form["category"]
            transaction_date = request.form["date"]

            # Acquire, Validate, Clean, Process, and Store
            transaction = process_transaction(
                name,
                amount,
                category,
                transaction_date,
                connection=conn,
                table="expenses",
                user_id=user_id
            )

            flash("Expense added successfully.")

        except (TransactionError, ValueError, TypeError) as error:
            flash(str(error))

        except sqlite3.Error as error:
            conn.rollback()

            log_pipeline(
                "Store",
                1,
                0,
                "FAILED",
                str(error)
            )

            flash("Unable to save expense. Please try again.")

        finally:
            conn.close()

        return redirect("/expenses")

    # Display Expense Records
    records = conn.execute(
        """SELECT * FROM expenses
        WHERE user_id = ? AND substr(date, 1, 7) = ?
        ORDER BY date DESC""",
        (user_id, selected_month)
    ).fetchall()

    today_date = date.today().isoformat()
    expense_budget = monthly_spending_status(
        conn, user_id, today_date[:7]
    )
    conn.close()

    return render_template(
        "expenses.html",
        records=records,
        selected_month=selected_month,
        today_date=today_date,
        expense_budget=expense_budget
    )


# DELETE EXPENSE
@app.route("/delete_expense/<int:expense_id>", methods=["POST"])
def delete_expense(expense_id):

    conn = connect_db()
    user_id = session["user_id"]

    try:
        cursor = conn.execute(
            "DELETE FROM expenses WHERE id = ? AND user_id = ?",
            (expense_id, user_id)
        )

        if cursor.rowcount == 0:

            log_pipeline(
                "Delete",
                1,
                0,
                "FAILED",
                "Expense record not found"
            )

            flash("Expense record not found.")

        else:

            conn.commit()

            log_pipeline(
                "Delete",
                1,
                1,
                "SUCCESS",
                "Expense deleted successfully"
            )

            flash("Expense deleted successfully.")

    except sqlite3.Error as error:

        conn.rollback()

        log_pipeline(
            "Delete",
            1,
            0,
            "FAILED",
            str(error)
        )

        flash("Unable to delete expense.")

    finally:
        conn.close()

    return redirect("/expenses")


# EDIT EXPENSE
@app.route("/edit_expense/<int:expense_id>", methods=["POST"])
def edit_expense(expense_id):

    conn = connect_db()
    user_id = session["user_id"]

    try:
        name = request.form["name"]
        amount = float(request.form["amount"])
        category = request.form["category"]
        transaction_date = request.form["date"]

        # Clean, Validate, and Process
        transaction = process_transaction(
            name,
            amount,
            category,
            transaction_date
        )

        cursor = conn.execute(
            """UPDATE expenses
            SET name = ?, amount = ?, category = ?, date = ?
            WHERE id = ? AND user_id = ?""",
            (
                transaction["name"],
                transaction["amount"],
                transaction["category"],
                transaction["date"],
                expense_id,
                user_id
            )
        )

        if cursor.rowcount == 0:

            log_pipeline(
                "Update",
                1,
                0,
                "FAILED",
                "Expense record not found"
            )

            flash("Expense record not found.")

        else:

            conn.commit()

            log_pipeline(
                "Update",
                1,
                1,
                "SUCCESS",
                "Expense updated successfully"
            )

            flash("Expense updated successfully.")

    except (TransactionError, ValueError, TypeError) as error:
        flash(str(error))

    except sqlite3.Error as error:

        conn.rollback()

        log_pipeline(
            "Update",
            1,
            0,
            "FAILED",
            str(error)
        )

        flash("Unable to update expense.")

    finally:
        conn.close()

    return redirect("/expenses")


# BUDGET--------------------------------


@app.route("/budget", methods=["GET", "POST"])
def budget():

    conn = connect_db()
    user_id = session["user_id"]

    current_month = date.today().strftime("%Y-%m")
    selected_month = request.args.get("month", current_month)

    if request.method == "POST":

        if request.form.get("action") == "overall_limit":
            try:
                amount = float(request.form["amount"])
                month = request.form["month"]
                if not math.isfinite(amount) or amount <= 0:
                    raise ValueError()
                if len(month) != 7 or date.fromisoformat(month + "-01").strftime("%Y-%m") != month:
                    raise ValueError()
            except (KeyError, TypeError, ValueError):
                conn.close()
                flash("Enter a valid monthly limit and month.")
                return redirect(url_for("budget", month=selected_month))

            existing_limit = conn.execute(
                """SELECT amount FROM monthly_limits
                WHERE user_id = ? AND month = ?""",
                (user_id, month)
            ).fetchone()
            if existing_limit:
                conn.execute(
                    "UPDATE monthly_limits SET amount = ? WHERE user_id = ? AND month = ?",
                    (amount, user_id, month)
                )
            else:
                conn.execute(
                    """INSERT INTO monthly_limits (user_id, month, amount)
                    VALUES (?, ?, ?)""",
                    (user_id, month, amount)
                )
            conn.commit()
            conn.close()
            flash("Overall monthly spending limit saved.")
            return redirect(url_for("budget", month=month))

        category = request.form["category"]
        amount = float(request.form["amount"])
        month = request.form["month"]

        conn.execute(
            """INSERT INTO budget (category, amount, month, user_id)
            VALUES (?, ?, ?, ?)""",
            (category, amount, month, user_id)
        )

        conn.commit()
        conn.close()

        return redirect(f"/budget?month={month}")

    # Budget Records
    records = conn.execute(
        """SELECT * FROM budget
        WHERE user_id = ? AND month = ?
        ORDER BY category""",
        (user_id, selected_month)
    ).fetchall()

    # Total Budget
    total_budget = conn.execute(
        "SELECT SUM(amount) FROM budget WHERE user_id = ? AND month = ?",
        (user_id, selected_month)
    ).fetchone()[0] or 0

    overall_limit_row = conn.execute(
        """SELECT amount FROM monthly_limits
        WHERE user_id = ? AND month = ?""",
        (user_id, selected_month)
    ).fetchone()
    overall_limit = overall_limit_row[0] if overall_limit_row else 0

    # Total Expenses
    total_spent = conn.execute(
        """SELECT SUM(amount) FROM expenses
        WHERE user_id = ? AND substr(date, 1, 7) = ?""",
        (user_id, selected_month)
    ).fetchone()[0] or 0

    remaining_budget = total_budget - total_spent

    if total_budget > 0:
        budget_percentage = (total_spent / total_budget) * 100
    else:
        budget_percentage = 0

    budget_percentage = min(budget_percentage, 100)

    # Spending per Category
    budget_categories = conn.execute(
        """SELECT category, SUM(amount)
        FROM budget
        WHERE user_id = ? AND month = ?
        GROUP BY category""",
        (user_id, selected_month)
    ).fetchall()

    expense_categories = conn.execute(
        """SELECT category, SUM(amount)
        FROM expenses
        WHERE user_id = ? AND substr(date, 1, 7) = ?
        GROUP BY category""",
        (user_id, selected_month)
    ).fetchall()

    spending_map = {
        category: amount
        for category, amount in expense_categories
    }

    category_budgets = []

    for category, amount in budget_categories:

        spent = spending_map.get(category, 0)
        percentage = (spent / amount * 100) if amount > 0 else 0

        category_budgets.append({
            "category": category,
            "budget": amount,
            "spent": spent,
            "remaining": amount - spent,
            "percentage": min(percentage, 100)
        })

    month_label = date(
        int(selected_month[:4]),
        int(selected_month[5:7]),
        1
    ).strftime("%B %Y")

    conn.close()

    return render_template(
        "budget.html",
        records=records,
        total_budget=total_budget,
        total_spent=total_spent,
        remaining_budget=remaining_budget,
        current_month=current_month,
        selected_month=selected_month,
        month_label=month_label,
        budget_percentage=budget_percentage,
        category_budgets=category_budgets,
        overall_limit=overall_limit,
        overall_remaining=overall_limit - total_spent,
        overall_percentage=(total_spent / overall_limit * 100) if overall_limit else 0,
        overall_warning=(overall_limit > 0 and total_spent >= overall_limit * 0.8 and total_spent < overall_limit),
        overall_exceeded=(overall_limit > 0 and total_spent >= overall_limit)
    )


# Delete Budget
@app.route("/delete_budget/<int:budget_id>", methods=["POST"])
def delete_budget(budget_id):

    conn = connect_db()
    user_id = session["user_id"]

    conn.execute(
        "DELETE FROM budget WHERE id = ? AND user_id = ?",
        (budget_id, user_id)
    )

    conn.commit()
    conn.close()

    return redirect("/budget")


# Edit Budget
@app.route("/edit_budget/<int:budget_id>", methods=["POST"])
def edit_budget(budget_id):

    conn = connect_db()
    user_id = session["user_id"]

    category = request.form["category"]
    amount = float(request.form["amount"])
    month = request.form["month"]

    conn.execute(
        """UPDATE budget
        SET category = ?, amount = ?, month = ?
        WHERE id = ? AND user_id = ?""",
        (category, amount, month, budget_id, user_id)
    )

    conn.commit()
    conn.close()

    return redirect("/budget")

# REPORTS

@app.route("/reports")
def reports():

    conn = connect_db()
    user_id = session["user_id"]

    current_month = date.today().strftime("%Y-%m")
    selected_month = request.args.get("month", current_month)

    selected_date = date.fromisoformat(selected_month + "-01")
    month_label = selected_date.strftime("%B %Y")

    # Total Income using Recursion
    income_amounts = conn.execute(
        """SELECT amount FROM income
        WHERE user_id = ? AND substr(date, 1, 7) = ?""",
        (user_id, selected_month)
    ).fetchall()

    total_income = recursive_sum(
        [item[0] for item in income_amounts]
    )

    # Total Expenses using Recursion
    expense_amounts = conn.execute(
        """SELECT amount FROM expenses
        WHERE user_id = ? AND substr(date, 1, 7) = ?""",
        (user_id, selected_month)
    ).fetchall()

    total_expenses = recursive_sum(
        [item[0] for item in expense_amounts]
    )

    net_savings = total_income - total_expenses

    # Income Records
    income_records = conn.execute(
        """SELECT source, category, date, amount
        FROM income
        WHERE user_id = ? AND substr(date, 1, 7) = ?
        ORDER BY date DESC""",
        (user_id, selected_month)
    ).fetchall()

    # Expense Records
    expense_records = conn.execute(
        """SELECT name, category, date, amount
        FROM expenses
        WHERE user_id = ? AND substr(date, 1, 7) = ?
        ORDER BY date DESC""",
        (user_id, selected_month)
    ).fetchall()

    # Last 6 Months Chart
    monthly_labels = []
    monthly_income = []
    monthly_expenses = []

    for i in range(5, -1, -1):

        year = selected_date.year
        month = selected_date.month - i

        while month <= 0:
            month += 12
            year -= 1

        month_date = date(year, month, 1)
        month_value = month_date.strftime("%Y-%m")

        monthly_labels.append(month_date.strftime("%b"))

        income = conn.execute(
            """SELECT SUM(amount) FROM income
            WHERE user_id = ? AND substr(date, 1, 7) = ?""",
            (user_id, month_value)
        ).fetchone()[0] or 0

        expenses = conn.execute(
            """SELECT SUM(amount) FROM expenses
            WHERE user_id = ? AND substr(date, 1, 7) = ?""",
            (user_id, month_value)
        ).fetchone()[0] or 0

        monthly_income.append(income)
        monthly_expenses.append(expenses)

    # Spending Summary by Category
    category_records = conn.execute(
        """SELECT COALESCE(category, 'Other'), SUM(amount)
        FROM expenses
        WHERE user_id = ? AND substr(date, 1, 7) = ?
        GROUP BY category
        ORDER BY SUM(amount) DESC""",
        (user_id, selected_month)
    ).fetchall()

    category_labels = [record[0] for record in category_records]
    category_amounts = [record[1] for record in category_records]

    conn.close()

    return render_template(
        "reports.html",
        selected_month=selected_month,
        month_label=month_label,
        total_income=total_income,
        total_expenses=total_expenses,
        net_savings=net_savings,
        income_records=income_records,
        expense_records=expense_records,
        monthly_labels=monthly_labels,
        monthly_income=monthly_income,
        monthly_expenses=monthly_expenses,
        category_labels=category_labels,
        category_amounts=category_amounts
    )


@app.route("/reports/import", methods=["POST"])
def import_transactions_csv():

    transaction_type = request.form.get("transaction_type", "")
    file = request.files.get("file")
    if transaction_type not in ("income", "expenses"):
        flash("Choose whether this CSV contains income or expenses.", "csv_error")
        return redirect(url_for("reports"))
    if not file or not file.filename or not file.filename.lower().endswith(".csv"):
        flash("Choose a CSV file to import.", "csv_error")
        return redirect(url_for("reports"))

    raw_data = file.stream.read(MAX_CSV_BYTES + 1)
    if not raw_data or len(raw_data) > MAX_CSV_BYTES:
        flash("CSV file is empty or exceeds the 2 MB size limit.", "csv_error")
        return redirect(url_for("reports"))

    try:
        text_data = raw_data.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text_data, newline=""))
    except (UnicodeDecodeError, csv.Error):
        flash("CSV must be valid UTF-8 text.", "csv_error")
        return redirect(url_for("reports"))

    label_field = "source" if transaction_type == "income" else "name"
    required_columns = {label_field, "amount", "category", "date"}
    if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)) or not required_columns.issubset(set(reader.fieldnames)):
        flash(
            "CSV columns must include: "
            + ", ".join((label_field, "amount", "category", "date")),
            "csv_error"
        )
        return redirect(url_for("reports"))

    categories = INCOME_CATEGORIES if transaction_type == "income" else EXPENSE_CATEGORIES
    table = transaction_type
    user_id = session["user_id"]
    conn = connect_db()
    existing_rows = conn.execute(
        f"SELECT {'source' if table == 'income' else 'name'}, amount, category, date "
        f"FROM {table} WHERE user_id = ?",
        (user_id,)
    ).fetchall()
    seen = {
        (row[0].strip().casefold(), round(float(row[1]), 2),
         row[2].strip().casefold(), row[3].strip())
        for row in existing_rows
    }
    imported = 0
    rejected = []

    try:
        for row_number, row in enumerate(reader, start=2):
            if None in row or any(value is None for value in row.values()):
                rejected.append(f"Row {row_number}: malformed row or missing field.")
                continue
            name = (row.get(label_field) or "").strip()
            category = (row.get("category") or "").strip()
            transaction_date = (row.get("date") or "").strip()
            try:
                amount = float((row.get("amount") or "").strip())
                if not math.isfinite(amount) or amount <= 0:
                    raise ValueError("amount must be a finite number greater than zero")
                if round(amount, 2) <= 0:
                    raise ValueError("amount must be at least 0.01 after currency rounding")
            except (TypeError, ValueError) as error:
                rejected.append(f"Row {row_number}: invalid amount ({error}).")
                continue
            try:
                if len(transaction_date) != 10 or date.fromisoformat(transaction_date).isoformat() != transaction_date:
                    raise ValueError()
            except ValueError:
                rejected.append(f"Row {row_number}: date must use YYYY-MM-DD format.")
                continue
            if not name:
                rejected.append(f"Row {row_number}: {label_field} is required.")
                continue
            if category not in categories:
                rejected.append(f"Row {row_number}: unsupported {transaction_type} category '{category}'.")
                continue

            duplicate_key = (name.casefold(), round(amount, 2), category.casefold(), transaction_date)
            if duplicate_key in seen:
                rejected.append(f"Row {row_number}: duplicate transaction.")
                continue
            try:
                process_transaction(
                    name, amount, category, transaction_date,
                    connection=conn, table=table, user_id=user_id
                )
                seen.add(duplicate_key)
                imported += 1
            except (TransactionError, ValueError, TypeError, sqlite3.Error) as error:
                conn.rollback()
                rejected.append(f"Row {row_number}: {error}")
    except csv.Error as error:
        rejected.append(f"CSV parsing error: {error}")
    finally:
        conn.close()

    flash(f"CSV import complete: {imported} imported, {len(rejected)} rejected.", "csv_summary")
    for error in rejected:
        flash(error, "csv_error")
    return redirect(url_for("reports"))


@app.route("/reports/export/<transaction_type>")
def export_transactions_csv(transaction_type):

    if transaction_type not in ("income", "expenses"):
        return "Unknown export type.", 404

    conn = connect_db()
    user_id = session["user_id"]
    if transaction_type == "income":
        rows = conn.execute(
            """SELECT source, amount, category, date FROM income
            WHERE user_id = ? ORDER BY date, id""",
            (user_id,)
        ).fetchall()
        headers = ("source", "amount", "category", "date")
    else:
        rows = conn.execute(
            """SELECT name, amount, category, date FROM expenses
            WHERE user_id = ? ORDER BY date, id""",
            (user_id,)
        ).fetchall()
        headers = ("name", "amount", "category", "date")
    conn.close()

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerows(rows)
    response = make_response(output.getvalue())
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    response.headers["Content-Disposition"] = f"attachment; filename=mybudget_{transaction_type}.csv"
    return response


@app.route("/reports/export/<transaction_type>.xlsx")
def export_transactions_excel(transaction_type):

    if transaction_type not in ("income", "expenses"):
        return "Unknown export type.", 404

    conn = connect_db()
    user_id = session["user_id"]
    if transaction_type == "income":
        rows = conn.execute(
            """SELECT source, amount, category, date FROM income
            WHERE user_id = ? ORDER BY date, id""",
            (user_id,)
        ).fetchall()
        headers = ("Source", "Amount", "Category", "Date")
        sheet_title = "Income"
    else:
        rows = conn.execute(
            """SELECT name, amount, category, date FROM expenses
            WHERE user_id = ? ORDER BY date, id""",
            (user_id,)
        ).fetchall()
        headers = ("Name", "Amount", "Category", "Date")
        sheet_title = "Expenses"
    conn.close()

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = sheet_title
    worksheet.append(headers)

    header_fill = PatternFill("solid", fgColor="D9D9D9")
    header_font = Font(bold=True, color="1F2937")
    thin_gray = Side(style="thin", color="DCE2EB")
    cell_border = Border(
        left=thin_gray, right=thin_gray, top=thin_gray, bottom=thin_gray
    )

    for cell in worksheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = cell_border

    for name, amount, category, transaction_date in rows:
        try:
            excel_date = date.fromisoformat(transaction_date)
        except (TypeError, ValueError):
            excel_date = transaction_date
        worksheet.append((name, amount, category, excel_date))
        row_number = worksheet.max_row
        # Transaction labels are text, even if they begin with a formula marker.
        worksheet.cell(row=row_number, column=1).data_type = "s"
        worksheet.cell(row=row_number, column=3).data_type = "s"
        worksheet.cell(row=row_number, column=2).number_format = '"₱"#,##0.00'
        if isinstance(excel_date, date):
            worksheet.cell(row=row_number, column=4).number_format = "mm/dd/yyyy"
        row_fill = PatternFill("solid", fgColor="F2F2F2")
        for cell in worksheet[row_number]:
            cell.fill = row_fill
            cell.border = cell_border
            cell.alignment = Alignment(
                horizontal="center", vertical="center", wrap_text=True
            )

    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = worksheet.dimensions

    def displayed_cell_value(cell):
        if cell.value is None:
            return ""
        if cell.column == 2 and cell.row > 1:
            return f"₱{cell.value:,.2f}"
        if cell.column == 4 and isinstance(cell.value, date):
            return cell.value.strftime("%m/%d/%Y")
        return str(cell.value)

    for column_cells in worksheet.columns:
        column_letter = column_cells[0].column_letter
        content_width = max(
            len(displayed_cell_value(cell))
            for cell in column_cells
        )
        worksheet.column_dimensions[column_letter].width = max(
            min(content_width + 2, 255), 12
        )

    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)

    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"mybudget_{transaction_type}.xlsx"
    )


# REST API: Income, Expenses, and Budget
# These routes intentionally remain separate from the existing HTML routes.
API_RESOURCES = {
    "income": ("income", ("source", "amount", "date", "category"), "date"),
    "expenses": ("expenses", ("name", "amount", "date", "category"), "date"),
    "budget": ("budget", ("category", "amount", "month"), "month"),
}


def require_bearer_token(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        authorization = request.headers.get("Authorization", "")
        scheme, separator, token = authorization.partition(" ")
        if not separator or scheme.lower() != "bearer" or not token.strip():
            return jsonify({"error": "Authentication required."}), 401

        token_hash = hashlib.sha256(token.strip().encode("utf-8")).hexdigest()
        conn = connect_db()
        try:
            row = conn.execute(
                """SELECT user_id, expires_at FROM api_tokens
                WHERE token_hash = ?""",
                (token_hash,)
            ).fetchone()
            if row is None or row[1] <= int(time.time()):
                if row is not None:
                    conn.execute(
                        "DELETE FROM api_tokens WHERE token_hash = ?",
                        (token_hash,)
                    )
                    conn.commit()
                return jsonify({"error": "Authentication required."}), 401
            g.api_user_id = row[0]
        except sqlite3.Error:
            app.logger.exception("Unable to validate API token")
            return jsonify({"error": "A database error occurred."}), 500
        finally:
            conn.close()
        return view(*args, **kwargs)
    return wrapped


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "A JSON email and password are required."}), 400
    email = payload.get("email")
    password = payload.get("password")
    if not isinstance(email, str) or not email.strip() or not isinstance(password, str) or not password:
        return jsonify({"error": "A JSON email and password are required."}), 400

    conn = connect_db()
    try:
        user = conn.execute(
            "SELECT id, password FROM users WHERE email = ?",
            (email.strip(),)
        ).fetchone()
    finally:
        conn.close()
    if not user or not check_password_hash(user[1], password):
        return jsonify({"error": "Invalid email or password."}), 401

    token = secrets.token_urlsafe(32)
    expires_at = int(time.time()) + 12 * 60 * 60
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    conn = connect_db()
    try:
        conn.execute(
            "INSERT INTO api_tokens (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
            (token_hash, user[0], expires_at)
        )
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        app.logger.exception("Unable to create API token")
        return jsonify({"error": "Unable to authenticate at this time."}), 500
    finally:
        conn.close()
    return jsonify({
        "success": True,
        "message": "Authentication successful",
        "token": token,
        "expires_in": 43200
    }), 200


def _api_error(message, status):
    return jsonify({"error": message}), status


def _api_payload(resource):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ValueError("Request body must be a JSON object.")

    table, fields, period_field = API_RESOURCES[resource]
    required = fields
    missing = [field for field in required if field not in payload]
    if missing:
        raise ValueError("Missing required fields: " + ", ".join(missing))

    values = {field: payload[field] for field in fields}
    text_fields = [field for field in fields if field not in ("amount",)]
    for field in text_fields:
        value = values[field]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} must be a non-empty string.")
        values[field] = value.strip()

    amount = values["amount"]
    if isinstance(amount, bool):
        raise ValueError("amount must be a number greater than zero.")
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        raise ValueError("amount must be a number greater than zero.")
    if not math.isfinite(amount) or amount <= 0:
        raise ValueError("amount must be a finite number greater than zero.")
    values["amount"] = amount

    try:
        if period_field == "date":
            date.fromisoformat(values[period_field])
            if len(values[period_field]) != 10:
                raise ValueError()
        else:
            if len(values[period_field]) != 7:
                raise ValueError()
            date.fromisoformat(values[period_field] + "-01")
    except ValueError:
        expected = "YYYY-MM-DD" if period_field == "date" else "YYYY-MM"
        raise ValueError(f"{period_field} must use {expected} format.")
    return values


def _api_crud(resource, record_id=None):
    table, fields, _ = API_RESOURCES[resource]
    user_id = g.api_user_id
    conn = connect_db()
    try:
        if request.method == "GET":
            rows = conn.execute(
                f"SELECT id, {', '.join(fields)} FROM {table} "
                "WHERE user_id = ? ORDER BY id",
                (user_id,)
            ).fetchall()
            return jsonify({"success": True, "data": [
                dict(zip(("id",) + fields, row)) for row in rows
            ]}), 200

        if request.method == "POST":
            values = _api_payload(resource)
            cursor = conn.execute(
                f"INSERT INTO {table} ({', '.join(fields)}, user_id) "
                f"VALUES ({', '.join('?' for _ in fields)}, ?)",
                tuple(values[field] for field in fields) + (user_id,)
            )
            conn.commit()
            row = conn.execute(
                f"SELECT id, {', '.join(fields)} FROM {table} "
                "WHERE id = ? AND user_id = ?",
                (cursor.lastrowid, user_id)
            ).fetchone()
            return jsonify({"success": True, "data": dict(zip(("id",) + fields, row))}), 201

        if request.method == "PUT":
            values = _api_payload(resource)
            cursor = conn.execute(
                f"UPDATE {table} SET " +
                ", ".join(f"{field} = ?" for field in fields) +
                " WHERE id = ? AND user_id = ?",
                tuple(values[field] for field in fields) + (record_id, user_id)
            )
            if cursor.rowcount == 0:
                conn.rollback()
                return _api_error("Record not found.", 404)
            conn.commit()
            row = conn.execute(
                f"SELECT id, {', '.join(fields)} FROM {table} "
                "WHERE id = ? AND user_id = ?",
                (record_id, user_id)
            ).fetchone()
            return jsonify({"success": True, "data": dict(zip(("id",) + fields, row))}), 200

        cursor = conn.execute(
            f"DELETE FROM {table} WHERE id = ? AND user_id = ?",
            (record_id, user_id)
        )
        if cursor.rowcount == 0:
            conn.rollback()
            return _api_error("Record not found.", 404)
        conn.commit()
        return jsonify({"success": True,
                        "message": "Record deleted successfully.",
                        "id": record_id}), 200
    except ValueError as error:
        conn.rollback()
        return _api_error(str(error), 400)
    except sqlite3.Error:
        conn.rollback()
        app.logger.exception("Database error in %s API", resource)
        return _api_error("A database error occurred.", 500)
    except Exception:
        conn.rollback()
        app.logger.exception("Unexpected error in %s API", resource)
        return _api_error("An internal server error occurred.", 500)
    finally:
        conn.close()


@app.route("/api/income", methods=["GET", "POST"])
@app.route("/api/income/<int:record_id>", methods=["PUT", "DELETE"])
@require_bearer_token
def api_income(record_id=None):
    return _api_crud("income", record_id)


@app.route("/api/expenses", methods=["GET", "POST"])
@app.route("/api/expenses/<int:record_id>", methods=["PUT", "DELETE"])
@require_bearer_token
def api_expenses(record_id=None):
    return _api_crud("expenses", record_id)


@app.route("/api/budget", methods=["GET", "POST"])
@app.route("/api/budget/<int:record_id>", methods=["PUT", "DELETE"])
@require_bearer_token
def api_budget(record_id=None):
    return _api_crud("budget", record_id)


# CURRENCY CONVERTER
@app.route("/currency")
def currency():

    return render_template("currency.html")


# Currency Exchange API
@app.route("/api/exchange-rate")
def exchange_rate():

    from_currency = request.args.get("from", "").upper()
    to_currency = request.args.get("to", "").upper()

    allowed_currencies = ["PHP", "USD", "EUR", "JPY", "GBP"]

    if from_currency not in allowed_currencies or to_currency not in allowed_currencies:
        return jsonify({"error": "Invalid currency selected."}), 400

    if from_currency == to_currency:
        return jsonify({
            "error": "Source and target currencies are the same. Please select a different target currency."
        }), 400

    try:
        rate = get_exchange_rate(from_currency, to_currency)

        return jsonify({
            "from": from_currency,
            "to": to_currency,
            "rate": rate
        })

    except CurrencyAPIError:
        return jsonify({
            "error": "Currency exchange service is currently unavailable."
        }), 503



# Pipeline Logs Page
@app.route("/architecture")
def architecture():

    return render_template("architecture.html")


@app.route("/pipeline-logs")
def pipeline_logs():

    logs = read_pipeline_logs()

    return render_template(
        "pipeline_logs.html",
        logs=logs
    )

# RUN APPLICATION
if __name__ == "__main__":
    create_table()
    app.run(debug=True, port=5001)

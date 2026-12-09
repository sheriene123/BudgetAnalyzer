# Stage 5: Store

def store_transaction(connection, table, transaction, user_id):

    if table == "income":
        connection.execute(
            """
            INSERT INTO income
            (source, amount, date, category, user_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                transaction["name"],
                transaction["amount"],
                transaction["date"],
                transaction["category"],
                user_id
            )
        )

    elif table == "expenses":
        connection.execute(
            """
            INSERT INTO expenses
            (name, amount, date, category, user_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                transaction["name"],
                transaction["amount"],
                transaction["date"],
                transaction["category"],
                user_id
            )
        )

    else:
        raise ValueError("Invalid transaction table.")

    connection.commit()

    return transaction
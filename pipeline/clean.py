
# Stage 3: Clean / Preprocess

def clean_transaction(transaction):

    cleaned_transaction = {
        "name": transaction["name"].strip(),
        "amount": transaction["amount"],
        "category": transaction["category"].strip(),
        "date": transaction["date"].strip()
    }

    return cleaned_transaction


# Remove Duplicate Transactions using Set
def remove_duplicates(transactions):

    unique_transactions = []
    seen = set()

    for transaction in transactions:

        record = (
            transaction["name"],
            transaction["amount"],
            transaction["category"],
            transaction["date"]
        )

        if record not in seen:
            seen.add(record)
            unique_transactions.append(transaction)

    return unique_transactions

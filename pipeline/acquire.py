# Stage 1: Acquire

def acquire_transaction(name, amount, category, transaction_date):

    transaction = {
        "name": name,
        "amount": amount,
        "category": category,
        "date": transaction_date
    }

    return transaction
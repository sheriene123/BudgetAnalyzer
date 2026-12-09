# Stage 4: Process

class TransactionProcessor:

    def process(self, transaction):

        processed_transaction = transaction.copy()

        processed_transaction["amount"] = round(
            processed_transaction["amount"], 2
        )

        return processed_transaction
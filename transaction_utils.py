import math
import pandas as pd
from flask import Response
from datetime import datetime


def search_transactions(transactions, keyword):
    """Search transactions using case-insensitive linear search."""

    keyword = keyword.strip().casefold()

    if not keyword:
        return transactions

    results = []

    for transaction in transactions:

        searchable_text = " ".join(
            str(value) for value in dict(transaction).values()
            if value is not None
        ).casefold()

        if keyword in searchable_text:
            results.append(transaction)

    return results


def sort_transactions(transactions, sort_by="date_desc"):
    """Sort transactions using Python's built-in sorting algorithm."""

    sorting_options = {
        "date_desc": ("transaction_date", True),
        "date_asc": ("transaction_date", False),
        "amount_desc": ("amount", True),
        "amount_asc": ("amount", False),
        "description_asc": ("description", False),
        "description_desc": ("description", True)
    }

    field, descending = sorting_options.get(
        sort_by, ("transaction_date", True)
    )

    def sort_key(transaction):
        value = transaction[field]

        if isinstance(value, str):
            return value.casefold()

        return value

    return sorted(
        transactions,
        key=sort_key,
        reverse=descending
    )


def paginate_transactions(transactions, page=1, per_page=10):
    """Return a subset of transactions and pagination metadata."""

    if per_page not in (10, 25, 50):
        per_page = 10

    total_transactions = len(transactions)

    total_pages = max(
        1, math.ceil(total_transactions / per_page)
    )

    page = max(1, min(page, total_pages))

    start = (page - 1) * per_page
    end = start + per_page

    return {
        "transactions": transactions[start:end],
        "page": page,
        "per_page": per_page,
        "total_pages": total_pages,
        "total_transactions": total_transactions,
        "start": start + 1 if total_transactions else 0,
        "end": min(end, total_transactions),
        "has_previous": page > 1,
        "has_next": page < total_pages
    }


def export_transactions_csv(transactions):

    df = pd.DataFrame(
        [dict(transaction) for transaction in transactions]
    )

    filename = f"transactions_{datetime.now():%Y-%m-%d_%H%M%S}.csv"

    return Response(
        df.to_csv(index=False).encode("utf-8-sig"),
        mimetype="text/csv",
        headers={
            "Content-Disposition":
                f'attachment; filename="{filename}"'
        }
    )
import math
import pandas as pd
from flask import Response
from datetime import datetime


def search_transactions(transactions, keyword):
    """Search transactions using case-insensitive linear search."""

    # Remove leading and trailing spaces and normalize the keyword
    # to make the search case-insensitive
    keyword = keyword.strip().casefold()

    # Return all transactions if no search keyword is provided
    if not keyword:
        return transactions

    # Store transactions that match the search keyword
    results = []

    # Perform a linear search by visiting each transaction
    for transaction in transactions:

        # Convert the transaction into a dictionary, combine its
        # non-null values into a single searchable string,
        # and normalize the text for case-insensitive comparison
        searchable_text = " ".join(
            str(value) for value in dict(transaction).values()
            if value is not None
        ).casefold()

        # Check whether the keyword appears in any transaction field
        if keyword in searchable_text:
            results.append(transaction)

    # Return all matching transactions
    return results

def sort_transactions(transactions, sort_by="recently_added"):
    """Sort transactions using Python's built-in sorting algorithm."""

    sorting_options = {
        "recently_added": ("transaction_id", True),
        "oldest_added": ("transaction_id", False),
        "date_desc": ("transaction_date", True),
        "date_asc": ("transaction_date", False),
        "amount_desc": ("amount", True),
        "amount_asc": ("amount", False),
        "description_asc": ("description", False),
        "description_desc": ("description", True)
    }

    field, descending = sorting_options.get(
        sort_by, ("transaction_id", True)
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

    # Default to 10 
    if per_page not in (10, 25, 50):
        per_page = 10

    # Count the total number transactions
    total_transactions = len(transactions)

    # Calculate the total number of pages
    # Round up to include partially filled pages
    # Maintain at least one page even when no transactions exist
    total_pages = max(
        1, math.ceil(total_transactions / per_page)
    )

    # Ensure the requested page is within the valid page range
    page = max(1, min(page, total_pages))

    # Calculate the starting and ending indexes for the current page
    start = (page - 1) * per_page
    end = start + per_page

    # Return the transactions for the current page along with
    return {
        # Extract the current page
        "transactions": transactions[start:end],

        # Current page number
        "page": page,

        # Maximum number of transactions per page
        "per_page": per_page,

        # Total number of available pages
        "total_pages": total_pages,

        # Total number of matching transactions
        "total_transactions": total_transactions,

        # Position of the first displayed transaction
        "start": start + 1 if total_transactions else 0,

        # Position of the last displayed transaction
        "end": min(end, total_transactions),

        # Determine whether previous and next pages are available
        "has_previous": page > 1,
        "has_next": page < total_pages
    }


def export_transactions_csv(transactions):
    """Export transaction records as a downloadable CSV file."""

    # Convert SQLite Row objects into dictionaries
    df = pd.DataFrame(
        [dict(transaction) for transaction in transactions]
    )

    # Generate filenames with timestamp to distinguish exported files
    filename = f"transactions_{datetime.now():%Y-%m-%d_%H%M%S}.csv"

    # Convert the DataFrame into CSV format without index
    return Response(
        df.to_csv(index=False),

        # Specify the response content type
        mimetype="text/csv",

        headers={
            "Content-Disposition":
                f'attachment; filename="{filename}"'
        }
    )
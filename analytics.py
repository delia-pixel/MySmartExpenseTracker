import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from database import get_db_connection


# Consistent color palette across dashboard visualizations
INCOME_COLOR = "#0D9488"
EXPENSE_COLOR = "#F59E0B"
NET_COLOR = "#2563EB"

CATEGORY_COLORS = [
    "#6366F1",
    "#14B8A6",
    "#F59E0B",
    "#3B82F6",
    "#EC4899",
    "#8B5CF6",
    "#64748B",
    "#EF4444"
]


def load_transactions(
    start_date=None,
    end_date=None,
    account_id=None
):
    """Retrieve and prepare transaction data for financial analysis."""

    conn = get_db_connection()

    # Join transactions with their associated categories and accounts
    query = """
        SELECT
            t.transaction_id,
            t.transaction_date,
            t.description,
            t.amount,
            t.transaction_type,
            t.custom_category,
            c.category_name,
            a.account_name,
            t.account_id
        FROM transactions t
        JOIN categories c
            ON t.category_id = c.category_id
        JOIN accounts a
            ON t.account_id = a.account_id
        WHERE 1 = 1
    """

    params = []

    # Dynamically apply optional filters using parameterized queries
    # to prevent SQL injection
    if start_date:
        query += " AND t.transaction_date >= ?"
        params.append(start_date)

    if end_date:
        query += " AND t.transaction_date <= ?"
        params.append(end_date)

    if account_id:
        query += " AND t.account_id = ?"
        params.append(account_id)

    # Load query results into a DataFrame and ensure the
    # database connection is closed even if an error occurs
    try:
        df = pd.read_sql_query(
            query, conn, params=params
        )
    finally:
        conn.close()

    # Convert columns to appropriate data types for analysis
    df["transaction_date"] = pd.to_datetime(
        df["transaction_date"]
    )

    df["amount"] = pd.to_numeric(df["amount"])

    # Extract year and month to support chronological aggregation
    # without combining months from different years
    df["month"] = (
        df["transaction_date"]
        .dt.to_period("M")
        .astype(str)
    )

    return df


def calculate_kpis(df):
    """Calculate key financial performance indicators."""

    # Separate income and expense transactions
    income = df[
        df["transaction_type"] == "income"
    ]

    expenses = df[
        df["transaction_type"] == "expense"
    ]

    total_income = income["amount"].sum()

    total_expenses = expenses["amount"].sum()

    # Calculate the difference between recorded income and expenses
    net_cash_flow = total_income - total_expenses

    # Calculate the percentage of income remaining after expenses.
    # Return None when no income exists to avoid division by zero.
    savings_rate = (
        net_cash_flow / total_income * 100
        if total_income > 0
        else None
    )

    # Avoid returning NaN when there are no expense transactions
    average_expense = (
        expenses["amount"].mean()
        if not expenses.empty
        else 0
    )

    # Return financial indicators as a dictionary for the dashboard
    return {
        "total_income": float(total_income),
        "total_expenses": float(total_expenses),
        "net_cash_flow": float(net_cash_flow),
        "savings_rate": savings_rate,
        "transaction_count": len(df),
        "expense_count": len(expenses),
        "income_count": len(income),
        "average_expense": float(average_expense)
    }


def style_chart(fig, height=350):
    """Apply consistent styling to all dashboard charts."""

    fig.update_layout(
        template="plotly_white",
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(
            family="Arial, sans-serif",
            size=13,
            color="#334155"
        ),
        margin=dict(
            l=45,
            r=25,
            t=25,
            b=45
        ),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0
        ),
        hoverlabel=dict(
            bgcolor="white",
            font_size=13
        )
    )

    fig.update_xaxes(
        showgrid=False
    )

    fig.update_yaxes(
        gridcolor="#E2E8F0",
        zerolinecolor="#CBD5E1"
    )

    return fig


def get_monthly_summary(df):
    """Aggregate income, expenses and net cash flow by month."""

    # Group transactions by month and type, then reshape the
    # results into separate income and expense columns.
    # Ensure both columns exist even if one transaction type is absent.
    monthly = (
        df.groupby(
            ["month", "transaction_type"]
        )["amount"]
        .sum()
        .unstack(fill_value=0)
        .reindex(
            columns=["income", "expense"],
            fill_value=0
        )
        .sort_index()
    )

    # Include missing months between the first and last recorded
    # transaction to maintain a continuous monthly timeline
    if not monthly.empty:

        months = pd.period_range(
            start=monthly.index.min(),
            end=monthly.index.max(),
            freq="M"
        ).astype(str)

        monthly = monthly.reindex(
            months, fill_value=0
        )

    monthly.index.name = "month"

    monthly = monthly.reset_index()

    # Calculate the net cash flow for each month
    monthly["net_cash_flow"] = (
        monthly["income"] - monthly["expense"]
    )

    return monthly


def income_expense_chart(df):
    """Create a grouped bar chart comparing monthly income and expenses."""

    monthly = get_monthly_summary(df)

    fig = go.Figure()

    # Add monthly income as the first bar series
    fig.add_trace(
        go.Bar(
            x=monthly["month"],
            y=monthly["income"],
            name="Income",
            marker_color=INCOME_COLOR,
            hovertemplate=(
                "%{x}<br>"
                "Income: $%{y:,.2f}"
                "<extra></extra>"
            )
        )
    )

    # Add monthly expenses as the second bar series
    fig.add_trace(
        go.Bar(
            x=monthly["month"],
            y=monthly["expense"],
            name="Expenses",
            marker_color=EXPENSE_COLOR,
            hovertemplate=(
                "%{x}<br>"
                "Expenses: $%{y:,.2f}"
                "<extra></extra>"
            )
        )
    )

    # Display income and expense bars side by side for comparison
    fig.update_layout(
        barmode="group",
        bargap=0.30,
        yaxis_tickprefix="$",
        xaxis_title=None,
        yaxis_title=None
    )

    return style_chart(fig)


def expense_category_chart(df):
    """Create a donut chart showing expense distribution by category."""

    expenses = df[
        df["transaction_type"] == "expense"
    ]

    # Aggregate expenses by category and rank them by total amount
    category_summary = (
        expenses.groupby("category_name")["amount"]
        .sum()
        .reset_index()
        .sort_values("amount", ascending=False)
    )

    total = category_summary["amount"].sum()

    fig = px.pie(
        category_summary,
        names="category_name",
        values="amount",
        hole=0.65,
        color_discrete_sequence=CATEGORY_COLORS
    )

    # Display each category's percentage contribution to total expenses
    fig.update_traces(
        textinfo="percent",
        marker=dict(
            line=dict(color="white", width=2)
        ),
        hovertemplate=(
            "%{label}<br>"
            "Amount: $%{value:,.2f}<br>"
            "Share: %{percent}"
            "<extra></extra>"
        )
    )

    # Display total expenses at the center of the donut chart
    fig.add_annotation(
        text=f"Total expenses<br><b>${total:,.2f}</b>",
        x=0.5,
        y=0.5,
        showarrow=False,
        font_size=16
    )

    fig = style_chart(fig)

    fig.update_layout(
        legend=dict(
            orientation="v",
            x=1.02,
            y=0.5
        ),
        margin=dict(l=15, r=15, t=20, b=20)
    )

    return fig


def net_cash_flow_chart(df):
    """Visualize monthly net cash flow trends using a line chart."""

    monthly = get_monthly_summary(df)

    fig = go.Figure()

    # Plot monthly net cash flow to identify financial
    # surpluses, deficits and changes over time
    fig.add_trace(
        go.Scatter(
            x=monthly["month"],
            y=monthly["net_cash_flow"],
            mode="lines+markers",
            name="Net cash flow",
            line=dict(
                color=NET_COLOR,
                width=3
            ),
            marker=dict(size=8),
            fill="tozeroy",
            fillcolor="rgba(37,99,235,0.10)",
            hovertemplate=(
                "%{x}<br>"
                "Net cash flow: $%{y:,.2f}"
                "<extra></extra>"
            )
        )
    )

    # Add a zero reference line to distinguish positive
    # cash flow from negative cash flow
    fig.add_hline(
        y=0,
        line_dash="dash",
        line_color="#94A3B8"
    )

    fig.update_layout(
        showlegend=False,
        yaxis_tickprefix="$"
    )

    return style_chart(fig)


def top_expenses_chart(df):
    """Display the five categories with the highest total expenses."""

    expenses = df[
        df["transaction_type"] == "expense"
    ]

    # Aggregate expenses by category and select the five largest.
    # Sort in ascending order for the horizontal bar chart.
    top_categories = (
        expenses.groupby("category_name")["amount"]
        .sum()
        .nlargest(5)
        .reset_index()
        .sort_values("amount")
    )

    fig = px.bar(
        top_categories,
        x="amount",
        y="category_name",
        orientation="h",
        text_auto=".2f"
    )

    fig.update_traces(
        marker_color="#6366F1",
        textposition="auto",
        hovertemplate=(
            "%{y}<br>"
            "Expenses: $%{x:,.2f}"
            "<extra></extra>"
        )
    )

    fig.update_layout(
        xaxis_title=None,
        yaxis_title=None,
        xaxis_tickprefix="$",
        showlegend=False
    )

    return style_chart(fig)
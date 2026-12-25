"""Single-query analytics services for dashboard, wallets, and calendar."""

from __future__ import annotations

import calendar
import datetime
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.accounts.models import Scope
from apps.households.models import HouseholdMember
from apps.transactions.models import (
    MonthlyBudget,
    NoSpendDay,
    Transaction,
    TransactionType,
    Wallet,
)

THAI_MONTHS_SHORT = [
    "",
    "ม.ค.",
    "ก.พ.",
    "มี.ค.",
    "เม.ย.",
    "พ.ค.",
    "มิ.ย.",
    "ก.ค.",
    "ส.ค.",
    "ก.ย.",
    "ต.ค.",
    "พ.ย.",
    "ธ.ค.",
]

THAI_MONTHS_FULL = [
    "",
    "มกราคม",
    "กุมภาพันธ์",
    "มีนาคม",
    "เมษายน",
    "พฤษภาคม",
    "มิถุนายน",
    "กรกฎาคม",
    "สิงหาคม",
    "กันยายน",
    "ตุลาคม",
    "พฤศจิกายน",
    "ธันวาคม",
]


def _scoped_tx_qs(workspace, user):
    """Return Transaction queryset strictly isolated to the active workspace."""
    if workspace.is_household:
        return Transaction.objects.filter(
            scope=Scope.HOUSEHOLD,
            household=workspace.household,
        )
    return Transaction.objects.filter(
        scope=Scope.PERSONAL,
        created_by=user,
        household__isnull=True,
    )


def _scoped_wallet_qs(workspace, user, include_archived: bool = False):
    """Return Wallet queryset strictly isolated to the active workspace."""
    if workspace.is_household:
        qs = Wallet.objects.filter(scope=Scope.HOUSEHOLD, household=workspace.household)
    else:
        qs = Wallet.objects.filter(
            scope=Scope.PERSONAL,
            owner=user,
            household__isnull=True,
        )
    if not include_archived:
        qs = qs.filter(is_archived=False)
    return qs.order_by("name")


def _scoped_budget_qs(workspace, user, month_key: str):
    if workspace.is_household:
        return MonthlyBudget.objects.select_related("category").filter(
            scope=Scope.HOUSEHOLD,
            household=workspace.household,
            month_key=month_key,
        )
    return MonthlyBudget.objects.select_related("category").filter(
        scope=Scope.PERSONAL,
        user=user,
        household__isnull=True,
        month_key=month_key,
    )


def _scoped_nospend_qs(workspace, user):
    if workspace.is_household:
        return NoSpendDay.objects.filter(
            scope=Scope.HOUSEHOLD,
            household=workspace.household,
        )
    return NoSpendDay.objects.filter(
        scope=Scope.PERSONAL,
        user=user,
        household__isnull=True,
    )


def parse_month_key(month_key: str | None) -> tuple[int, int, str]:
    """Parse YYYY-MM into (year, month, normalized_key), defaulting to current month."""
    today = timezone.localdate()
    if month_key and len(month_key) == 7 and month_key[4] == "-":
        y_str, m_str = month_key.split("-", 1)
        if y_str.isdigit() and m_str.isdigit():
            y, m = int(y_str), int(m_str)
            if 2000 <= y <= 2100 and 1 <= m <= 12:
                return y, m, f"{y:04d}-{m:02d}"
    return today.year, today.month, f"{today.year:04d}-{today.month:02d}"


def _month_date_range(year: int, month: int) -> tuple[datetime.date, datetime.date]:
    last_day = calendar.monthrange(year, month)[1]
    return datetime.date(year, month, 1), datetime.date(year, month, last_day)


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + delta
    return total // 12, (total % 12) + 1


def get_wallet_balances(workspace, user, include_archived: bool = False) -> list[dict]:
    """Compute current balance per wallet using conditional SQL aggregates."""
    wallets = list(_scoped_wallet_qs(workspace, user, include_archived=include_archived))
    if not wallets:
        return []

    tx_qs = _scoped_tx_qs(workspace, user)
    out_agg = (
        tx_qs.values("wallet_id")
        .annotate(
            income=Sum(
                "amount",
                filter=Q(type=TransactionType.INCOME),
                default=Decimal("0.00"),
            ),
            expense=Sum(
                "amount",
                filter=Q(type=TransactionType.EXPENSE),
                default=Decimal("0.00"),
            ),
            transfer_out=Sum(
                "amount",
                filter=Q(type=TransactionType.TRANSFER),
                default=Decimal("0.00"),
            ),
            tx_out_count=Count("id"),
        )
    )
    out_map = {row["wallet_id"]: row for row in out_agg}

    in_agg = (
        tx_qs.filter(
            type=TransactionType.TRANSFER,
            destination_wallet_id__isnull=False,
        )
        .values("destination_wallet_id")
        .annotate(
            transfer_in=Sum("amount", default=Decimal("0.00")),
            tx_in_count=Count("id"),
        )
    )
    in_map = {row["destination_wallet_id"]: row for row in in_agg}

    results = []
    for wallet in wallets:
        row = out_map.get(wallet.id, {})
        in_row = in_map.get(wallet.id, {})
        income = row.get("income", Decimal("0.00"))
        expense = row.get("expense", Decimal("0.00"))
        transfer_out = row.get("transfer_out", Decimal("0.00"))
        transfer_in = in_row.get("transfer_in", Decimal("0.00"))
        tx_count = row.get("tx_out_count", 0) + in_row.get("tx_in_count", 0)
        balance = wallet.initial_balance + income - expense - transfer_out + transfer_in
        results.append(
            {
                "wallet": wallet,
                "income": income,
                "expense": expense,
                "transfer_out": transfer_out,
                "transfer_in": transfer_in,
                "tx_count": tx_count,
                "balance": balance,
            }
        )
    return results


def get_monthly_calendar(workspace, user, year: int, month: int) -> dict:
    """Build a Sun-Sat monthly calendar matrix with 1 query for daily totals."""
    start_date, end_date = _month_date_range(year, month)
    today = timezone.localdate()

    daily_rows = (
        _scoped_tx_qs(workspace, user)
        .filter(transaction_date__range=(start_date, end_date))
        .values("transaction_date")
        .annotate(
            income=Sum(
                "amount",
                filter=Q(type=TransactionType.INCOME),
                default=Decimal("0.00"),
            ),
            expense=Sum(
                "amount",
                filter=Q(type=TransactionType.EXPENSE),
                default=Decimal("0.00"),
            ),
        )
    )
    totals_by_date = {row["transaction_date"]: row for row in daily_rows}

    no_spend_dates = set(
        _scoped_nospend_qs(workspace, user)
        .filter(date__range=(start_date, end_date))
        .values_list("date", flat=True)
    )

    cal = calendar.Calendar(firstweekday=6)  # Sunday start
    weeks = []
    month_income = Decimal("0.00")
    month_expense = Decimal("0.00")
    no_spend_count = len(no_spend_dates)

    for week_dates in cal.monthdatescalendar(year, month):
        week_cells = []
        for d in week_dates:
            in_month = d.month == month
            row = totals_by_date.get(d) if in_month else None
            income = row["income"] if row else Decimal("0.00")
            expense = row["expense"] if row else Decimal("0.00")
            if in_month:
                month_income += income
                month_expense += expense
            is_no_spend = in_month and d in no_spend_dates
            week_cells.append(
                {
                    "date": d,
                    "date_iso": d.isoformat(),
                    "day": d.day,
                    "in_month": in_month,
                    "is_today": d == today,
                    "income": income,
                    "expense": expense,
                    "net": income - expense,
                    "is_no_spend": is_no_spend,
                    "has_activity": income > 0 or expense > 0,
                }
            )
        weeks.append(week_cells)

    prev_y, prev_m = _shift_month(year, month, -1)
    next_y, next_m = _shift_month(year, month, 1)
    min_year = min(today.year - 5, year)
    max_year = max(today.year + 2, year)

    return {
        "year": year,
        "month": month,
        "month_key": f"{year:04d}-{month:02d}",
        "month_label": f"{THAI_MONTHS_FULL[month]} {year + 543}",
        "month_choices": [(m, THAI_MONTHS_FULL[m]) for m in range(1, 13)],
        "year_choices": [(y, y + 543) for y in range(min_year, max_year + 1)],
        "is_current_month": year == today.year and month == today.month,
        "today_year": today.year,
        "today_month": today.month,
        "prev_year": prev_y,
        "prev_month": prev_m,
        "next_year": next_y,
        "next_month": next_m,
        "weeks": weeks,
        "month_income": month_income,
        "month_expense": month_expense,
        "month_net": month_income - month_expense,
        "no_spend_count": no_spend_count,
    }


def get_dashboard_summary(workspace, user, month_key: str | None = None) -> dict:
    """Assemble full dashboard metrics for the selected month and workspace."""
    year, month, normalized_key = parse_month_key(month_key)
    start_date, end_date = _month_date_range(year, month)
    today = timezone.localdate()

    tx_qs = _scoped_tx_qs(workspace, user)
    month_tx_qs = tx_qs.filter(transaction_date__range=(start_date, end_date))

    all_wallet_balances = get_wallet_balances(workspace, user, include_archived=True)
    wallet_balances = [w for w in all_wallet_balances if not w["wallet"].is_archived]
    archived_wallet_balances = [w for w in all_wallet_balances if w["wallet"].is_archived]
    total_balance = sum((w["balance"] for w in wallet_balances), Decimal("0.00"))
    archived_wallet_count = len(archived_wallet_balances)
    archived_balance_total = sum(
        (w["balance"] for w in archived_wallet_balances), Decimal("0.00")
    )

    month_totals = month_tx_qs.aggregate(
        income=Sum(
            "amount",
            filter=Q(type=TransactionType.INCOME),
            default=Decimal("0.00"),
        ),
        expense=Sum(
            "amount",
            filter=Q(type=TransactionType.EXPENSE),
            default=Decimal("0.00"),
        ),
    )
    month_income = month_totals["income"]
    month_expense = month_totals["expense"]
    month_net = month_income - month_expense

    # Expense breakdown by category for donut chart and budget comparison.
    cat_rows = list(
        month_tx_qs.filter(type=TransactionType.EXPENSE, category__isnull=False)
        .values(
            "category_id",
            "category__name",
            "category__icon",
            "category__color_hex",
        )
        .annotate(total=Sum("amount", default=Decimal("0.00")))
        .order_by("-total")
    )
    spent_by_cat = {row["category_id"]: row["total"] for row in cat_rows}

    expense_by_category = []
    donut_labels = []
    donut_values = []
    donut_colors = []
    for row in cat_rows:
        amount = row["total"]
        pct = (
            round(float((amount / month_expense) * Decimal("100")), 1)
            if month_expense > 0
            else 0.0
        )
        expense_by_category.append(
            {
                "category_id": row["category_id"],
                "name": row["category__name"],
                "icon": row["category__icon"],
                "color_hex": row["category__color_hex"],
                "total": amount,
                "percent": pct,
            }
        )
        donut_labels.append(row["category__name"])
        donut_values.append(float(amount))
        donut_colors.append(row["category__color_hex"])

    # 6-month trend in 1 query.
    trend_start_y, trend_start_m = _shift_month(year, month, -5)
    trend_start = datetime.date(trend_start_y, trend_start_m, 1)
    trend_raw = (
        tx_qs.filter(transaction_date__range=(trend_start, end_date))
        .values("transaction_date__year", "transaction_date__month")
        .annotate(
            income=Sum(
                "amount",
                filter=Q(type=TransactionType.INCOME),
                default=Decimal("0.00"),
            ),
            expense=Sum(
                "amount",
                filter=Q(type=TransactionType.EXPENSE),
                default=Decimal("0.00"),
            ),
        )
    )
    trend_map = {
        (row["transaction_date__year"], row["transaction_date__month"]): row
        for row in trend_raw
    }
    trend_labels = []
    trend_income = []
    trend_expense = []
    for offset in range(-5, 1):
        ty, tm = _shift_month(year, month, offset)
        trow = trend_map.get((ty, tm), {})
        trend_labels.append(f"{THAI_MONTHS_SHORT[tm]} {(ty + 543) % 100:02d}")
        trend_income.append(float(trow.get("income", Decimal("0.00"))))
        trend_expense.append(float(trow.get("expense", Decimal("0.00"))))

    # Budgets vs actual spent.
    budgets_qs = _scoped_budget_qs(workspace, user, normalized_key).order_by("category__name")
    budgets = []
    for b in budgets_qs:
        spent = spent_by_cat.get(b.category_id, Decimal("0.00"))
        percent = (
            int((spent / b.limit_amount) * Decimal("100"))
            if b.limit_amount > 0
            else 0
        )
        if percent >= 100:
            status = "EXCEEDED"
        elif percent >= 80:
            status = "WARNING"
        else:
            status = "OK"
        budgets.append(
            {
                "id": b.id,
                "category": b.category,
                "limit": b.limit_amount,
                "spent": spent,
                "percent": percent,
                "status": status,
                "remaining": b.limit_amount - spent,
            }
        )

    recent_transactions = list(
        tx_qs.select_related("wallet", "destination_wallet", "category", "created_by").order_by(
            "-transaction_date", "-created_at"
        )[:8]
    )

    member_summary = []
    if workspace.is_household:
        memberships = list(
            HouseholdMember.objects.select_related("user")
            .filter(household=workspace.household)
            .order_by("role", "joined_at")
        )
        spent_rows = (
            month_tx_qs.filter(type=TransactionType.EXPENSE)
            .values("created_by_id")
            .annotate(
                total_spent=Sum("amount", default=Decimal("0.00")),
                tx_count=Count("id"),
            )
        )
        spent_map = {r["created_by_id"]: r for r in spent_rows}
        for m in memberships:
            row = spent_map.get(m.user_id, {})
            total_spent = row.get("total_spent", Decimal("0.00"))
            tx_count = row.get("tx_count", 0)
            share_pct = (
                round(float((total_spent / month_expense) * Decimal("100")), 1)
                if month_expense > 0
                else 0.0
            )
            member_summary.append(
                {
                    "user": m.user,
                    "role": m.role,
                    "role_display": m.get_role_display(),
                    "total_spent": total_spent,
                    "tx_count": tx_count,
                    "share_percent": share_pct,
                }
            )
        member_summary.sort(key=lambda item: item["total_spent"], reverse=True)

    is_today_no_spend = _scoped_nospend_qs(workspace, user).filter(date=today).exists()

    prev_y, prev_m = _shift_month(year, month, -1)
    next_y, next_m = _shift_month(year, month, 1)

    return {
        "selected_month_key": normalized_key,
        "selected_month_label": f"{THAI_MONTHS_FULL[month]} {year + 543}",
        "prev_month_key": f"{prev_y:04d}-{prev_m:02d}",
        "next_month_key": f"{next_y:04d}-{next_m:02d}",
        "total_balance": total_balance,
        "wallet_balances": wallet_balances,
        "archived_wallet_count": archived_wallet_count,
        "archived_balance_total": archived_balance_total,
        "month_income": month_income,
        "month_expense": month_expense,
        "month_net": month_net,
        "donut_labels": donut_labels,
        "donut_values": donut_values,
        "donut_colors": donut_colors,
        "expense_by_category": expense_by_category,
        "trend_labels": trend_labels,
        "trend_income": trend_income,
        "trend_expense": trend_expense,
        "budgets": budgets,
        "recent_transactions": recent_transactions,
        "member_summary": member_summary,
        "is_today_no_spend": is_today_no_spend,
    }

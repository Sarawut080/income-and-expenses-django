"""Views for dashboard analytics and monthly calendar."""

from __future__ import annotations

import datetime
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Q, Sum
from django.http import HttpResponseBadRequest
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET

from apps.analytics.services import (
    THAI_MONTHS_FULL,
    _scoped_nospend_qs,
    _scoped_tx_qs,
    get_dashboard_summary,
    get_monthly_calendar,
)
from apps.transactions.models import TransactionType


@login_required
@require_GET
def dashboard(request):
    month_key = request.GET.get("month")
    summary = get_dashboard_summary(request.workspace, request.user, month_key=month_key)
    template_name = (
        "analytics/_dashboard_content.html"
        if request.htmx and request.htmx.target == "dashboard-content"
        else "analytics/dashboard.html"
    )
    return render(request, template_name, summary)


@login_required
@require_GET
def calendar_view(request):
    today = timezone.localdate()
    year_str = request.GET.get("year")
    month_str = request.GET.get("month")

    year = int(year_str) if year_str and year_str.isdigit() else today.year
    month = int(month_str) if month_str and month_str.isdigit() else today.month
    if not (2000 <= year <= 2100 and 1 <= month <= 12):
        year, month = today.year, today.month

    cal_data = get_monthly_calendar(request.workspace, request.user, year, month)
    template_name = (
        "analytics/_calendar_grid.html"
        if request.htmx and request.htmx.target == "calendar-grid-container"
        else "analytics/calendar.html"
    )
    return render(request, template_name, cal_data)


@login_required
@require_GET
def calendar_day(request, day_str: str):
    try:
        target_date = datetime.date.fromisoformat(day_str)
    except ValueError:
        return HttpResponseBadRequest("รูปแบบวันที่ไม่ถูกต้อง")

    tx_qs = (
        _scoped_tx_qs(request.workspace, request.user)
        .select_related("wallet", "destination_wallet", "category", "created_by")
        .filter(transaction_date=target_date)
        .order_by("-created_at")
    )
    transactions = list(tx_qs)
    totals = tx_qs.aggregate(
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
    is_no_spend = (
        _scoped_nospend_qs(request.workspace, request.user)
        .filter(date=target_date)
        .exists()
    )
    has_expense = totals["expense"] > 0

    return render(
        request,
        "analytics/_day_detail_drawer.html",
        {
            "target_date": target_date,
            "date_iso": target_date.isoformat(),
            "date_label": (
                f"{target_date.day} {THAI_MONTHS_FULL[target_date.month]} "
                f"{target_date.year + 543}"
            ),
            "transactions": transactions,
            "day_income": totals["income"],
            "day_expense": totals["expense"],
            "day_net": totals["income"] - totals["expense"],
            "is_no_spend": is_no_spend,
            "can_mark_no_spend": not has_expense,
        },
    )

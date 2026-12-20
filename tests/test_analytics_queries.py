"""Endpoint smoke tests, query-count bounds, and household member summary tests."""

from __future__ import annotations

import datetime
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Scope
from apps.analytics.services import (
    get_dashboard_summary,
    get_monthly_calendar,
    get_wallet_balances,
)
from apps.transactions.models import (
    Category,
    CategoryType,
    Transaction,
    TransactionType,
    Wallet,
)

pytestmark = pytest.mark.django_db


def test_anonymous_auth_pages_render_200(client):
    assert client.get(reverse("accounts:login")).status_code == 200
    assert client.get(reverse("accounts:register")).status_code == 200


def test_all_authenticated_endpoints_render_200(client_a):
    today_iso = timezone.localdate().isoformat()
    urls = [
        reverse("analytics:dashboard"),
        reverse("analytics:calendar"),
        reverse("analytics:calendar_day", args=[today_iso]),
        reverse("transactions:list"),
        reverse("transactions:wallets_budgets"),
        reverse("transactions:recurring"),
        reverse("households:manage"),
        reverse("accounts:settings"),
    ]
    for url in urls:
        resp = client_a.get(url)
        assert resp.status_code == 200, f"Unexpected status {resp.status_code} for {url}"


def test_monthly_calendar_bounded_queries(
    personal_ws_a,
    user_a,
    user_a_wallets,
    user_a_expense_cat,
):
    cash, _ = user_a_wallets
    txs = [
        Transaction(
            wallet=cash,
            category=user_a_expense_cat,
            created_by=user_a,
            scope=Scope.PERSONAL,
            type=TransactionType.EXPENSE,
            amount=Decimal("25.00"),
            transaction_date=datetime.date(2026, 12, (i % 28) + 1),
            note=f"tx-{i}",
        )
        for i in range(40)
    ]
    Transaction.objects.bulk_create(txs)

    with CaptureQueriesContext(connection) as ctx:
        cal = get_monthly_calendar(personal_ws_a, user_a, 2026, 12)

    assert len(ctx.captured_queries) <= 4
    assert cal["month_expense"] == Decimal("1000.00")


def test_wallet_balances_bounded_queries(
    personal_ws_a,
    user_a,
    user_a_wallets,
    user_a_expense_cat,
    user_a_income_cat,
):
    cash, bank = user_a_wallets
    txs = []
    for i in range(30):
        txs.append(
            Transaction(
                wallet=cash if i % 2 == 0 else bank,
                category=user_a_expense_cat,
                created_by=user_a,
                scope=Scope.PERSONAL,
                type=TransactionType.EXPENSE,
                amount=Decimal("10.00"),
                transaction_date=datetime.date(2026, 12, (i % 28) + 1),
            )
        )
    Transaction.objects.bulk_create(txs)

    with CaptureQueriesContext(connection) as ctx:
        balances = get_wallet_balances(personal_ws_a, user_a)

    assert len(ctx.captured_queries) <= 4
    assert len(balances) == 2


def test_household_dashboard_member_summary(
    household,
    household_ws_a,
    user_a,
    user_c,
    hh_member_c,
):
    hh_wallet = Wallet.objects.filter(scope=Scope.HOUSEHOLD, household=household).first()
    hh_cat = Category.objects.filter(
        scope=Scope.HOUSEHOLD, household=household, type=CategoryType.EXPENSE
    ).first()
    today = timezone.localdate()

    Transaction.objects.create(
        wallet=hh_wallet,
        category=hh_cat,
        created_by=user_a,
        household=household,
        scope=Scope.HOUSEHOLD,
        type=TransactionType.EXPENSE,
        amount=Decimal("300.00"),
        transaction_date=today,
    )
    Transaction.objects.create(
        wallet=hh_wallet,
        category=hh_cat,
        created_by=user_c,
        household=household,
        scope=Scope.HOUSEHOLD,
        type=TransactionType.EXPENSE,
        amount=Decimal("100.00"),
        transaction_date=today,
    )

    summary = get_dashboard_summary(household_ws_a, user_a)
    totals_by_user = {row["user"].id: row["total_spent"] for row in summary["member_summary"]}
    assert totals_by_user[user_a.id] == Decimal("300.00")
    assert totals_by_user[user_c.id] == Decimal("100.00")

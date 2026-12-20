"""Tests for Quick Add, transfers, NoSpendDay, budget alerts, and recurring rules."""

from __future__ import annotations

import datetime
import json
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Scope
from apps.analytics.services import get_dashboard_summary, get_wallet_balances
from apps.transactions.models import (
    Frequency,
    MonthlyBudget,
    NoSpendDay,
    QuickTemplate,
    RecurringRule,
    Transaction,
    TransactionType,
)
from apps.transactions.services import RecurringService, TransactionService

pytestmark = pytest.mark.django_db


def test_quick_add_creates_today_tx_and_sets_hx_trigger(client_a, user_a):
    tpl = QuickTemplate.objects.filter(scope=Scope.PERSONAL, user=user_a).first()
    resp = client_a.post(
        reverse("transactions:quick_add", args=[tpl.id]),
        HTTP_HX_REQUEST="true",
    )
    assert resp.status_code == 200
    assert "HX-Trigger" in resp
    payload = json.loads(resp["HX-Trigger"])
    assert payload.get("txUpdated") is True
    assert "showToast" in payload

    tx = Transaction.objects.get(created_by=user_a, note=tpl.title)
    assert tx.transaction_date == timezone.localdate()
    assert tx.amount == tpl.default_amount


def test_transfer_updates_balances_and_excluded_from_income_expense(
    personal_ws_a,
    user_a,
    user_a_wallets,
):
    cash, bank = user_a_wallets
    cash.initial_balance = Decimal("1000.00")
    cash.save(update_fields=["initial_balance"])
    bank.initial_balance = Decimal("500.00")
    bank.save(update_fields=["initial_balance"])

    TransactionService.create_transaction(
        personal_ws_a,
        user_a,
        tx_type=TransactionType.TRANSFER,
        amount=Decimal("250.00"),
        wallet=cash,
        destination_wallet=bank,
        transaction_date=timezone.localdate(),
        note="โอนเข้าธนาคาร",
    )

    balances = {
        row["wallet"].id: row["balance"]
        for row in get_wallet_balances(personal_ws_a, user_a)
    }
    assert balances[cash.id] == Decimal("750.00")
    assert balances[bank.id] == Decimal("750.00")

    summary = get_dashboard_summary(personal_ws_a, user_a)
    assert summary["month_income"] == Decimal("0.00")
    assert summary["month_expense"] == Decimal("0.00")


def test_no_spend_day_toggle_and_auto_clear(
    personal_ws_a,
    user_a,
    user_a_wallets,
    user_a_expense_cat,
):
    cash, _ = user_a_wallets
    target = timezone.localdate()

    # Toggle on
    state, _ = TransactionService.toggle_no_spend_day(personal_ws_a, user_a, target)
    assert state is True
    assert NoSpendDay.objects.filter(scope=Scope.PERSONAL, user=user_a, date=target).exists()

    # Toggle off
    state, _ = TransactionService.toggle_no_spend_day(personal_ws_a, user_a, target)
    assert state is False
    assert not NoSpendDay.objects.filter(scope=Scope.PERSONAL, user=user_a, date=target).exists()

    # Toggle on again, then adding an expense auto-clears it
    TransactionService.toggle_no_spend_day(personal_ws_a, user_a, target)
    TransactionService.create_transaction(
        personal_ws_a,
        user_a,
        tx_type=TransactionType.EXPENSE,
        amount=Decimal("50.00"),
        wallet=cash,
        category=user_a_expense_cat,
        transaction_date=target,
        note="ซื้อของ",
    )
    assert not NoSpendDay.objects.filter(scope=Scope.PERSONAL, user=user_a, date=target).exists()

    # Marking NoSpendDay when expense exists is blocked
    with pytest.raises(ValidationError):
        TransactionService.toggle_no_spend_day(personal_ws_a, user_a, target)


def test_budget_alert_warning_and_exceeded(
    personal_ws_a,
    user_a,
    user_a_wallets,
    user_a_expense_cat,
):
    cash, _ = user_a_wallets
    today = timezone.localdate()
    month_key = today.strftime("%Y-%m")

    MonthlyBudget.objects.create(
        user=user_a,
        scope=Scope.PERSONAL,
        category=user_a_expense_cat,
        month_key=month_key,
        limit_amount=Decimal("1000.00"),
    )

    _, alert_80 = TransactionService.create_transaction(
        personal_ws_a,
        user_a,
        tx_type=TransactionType.EXPENSE,
        amount=Decimal("800.00"),
        wallet=cash,
        category=user_a_expense_cat,
        transaction_date=today,
    )
    assert alert_80 is not None
    assert alert_80.level == "warning"

    summary_warn = get_dashboard_summary(personal_ws_a, user_a, month_key=month_key)
    assert summary_warn["budgets"][0]["status"] == "WARNING"

    _, alert_100 = TransactionService.create_transaction(
        personal_ws_a,
        user_a,
        tx_type=TransactionType.EXPENSE,
        amount=Decimal("250.00"),
        wallet=cash,
        category=user_a_expense_cat,
        transaction_date=today,
    )
    assert alert_100 is not None
    assert alert_100.level == "error"

    summary_exceeded = get_dashboard_summary(personal_ws_a, user_a, month_key=month_key)
    assert summary_exceeded["budgets"][0]["status"] == "EXCEEDED"


def test_recurring_service_eom_clamping_and_idempotency(
    user_a,
    user_a_wallets,
    user_a_expense_cat,
):
    cash, _ = user_a_wallets
    rule = RecurringRule.objects.create(
        user=user_a,
        scope=Scope.PERSONAL,
        wallet=cash,
        category=user_a_expense_cat,
        title="ค่าเช่าห้อง",
        type=TransactionType.EXPENSE,
        amount=Decimal("4500.00"),
        frequency=Frequency.MONTHLY,
        day_of_month=31,
        next_run_date=datetime.date(2026, 1, 31),
        is_active=True,
    )

    created = RecurringService.process_due_rules(as_of_date=datetime.date(2026, 1, 31))
    assert created == 1
    rule.refresh_from_db()
    assert rule.next_run_date == datetime.date(2026, 2, 28)

    tx = Transaction.objects.get(created_by=user_a, note="ค่าเช่าห้อง")
    assert tx.is_auto_generated is True
    assert tx.transaction_date == datetime.date(2026, 1, 31)

    # Idempotent on repeated run for the same date
    created_again = RecurringService.process_due_rules(as_of_date=datetime.date(2026, 1, 31))
    assert created_again == 0
    assert Transaction.objects.filter(created_by=user_a, note="ค่าเช่าห้อง").count() == 1


def test_run_recurring_management_command(user_a, user_a_wallets, user_a_expense_cat):
    cash, _ = user_a_wallets
    today = timezone.localdate()
    RecurringRule.objects.create(
        user=user_a,
        scope=Scope.PERSONAL,
        wallet=cash,
        category=user_a_expense_cat,
        title="อินเทอร์เน็ต",
        type=TransactionType.EXPENSE,
        amount=Decimal("599.00"),
        frequency=Frequency.MONTHLY,
        day_of_month=today.day,
        next_run_date=today,
        is_active=True,
    )

    call_command("run_recurring")
    assert Transaction.objects.filter(
        created_by=user_a,
        note="อินเทอร์เน็ต",
        is_auto_generated=True,
    ).exists()

    # Running a second time does not duplicate today's entry
    call_command("run_recurring")
    assert Transaction.objects.filter(
        created_by=user_a,
        note="อินเทอร์เน็ต",
        is_auto_generated=True,
    ).count() == 1

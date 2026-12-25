"""Tests for wallet deletion, actual balance entry, reconciliation, and archive consistency."""

from __future__ import annotations

import datetime
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Scope
from apps.analytics.services import get_dashboard_summary, get_wallet_balances
from apps.transactions.models import (
    Frequency,
    QuickTemplate,
    RecurringRule,
    Transaction,
    TransactionType,
    Wallet,
)
from apps.transactions.services import TransactionService

pytestmark = pytest.mark.django_db


def test_add_wallet_label_and_edit_modal_removes_initial_balance(client_a, user_a, user_a_wallets):
    cash, _ = user_a_wallets
    cash.initial_balance = Decimal("79.62")
    cash.save(update_fields=["initial_balance"])

    page = client_a.get(reverse("transactions:wallets_budgets"))
    assert page.status_code == 200
    html = page.content.decode("utf-8")
    assert "ยอดเงินในบัญชีจริง (บาท)" in html

    edit_modal = html.split("Edit Wallet Modal", 1)[1].split("Reconcile Actual Balance Modal", 1)[0]
    assert "ยอดเริ่มต้น" not in edit_modal
    assert 'name="initial_balance"' not in edit_modal

    # Even if a client manually submits initial_balance on edit, backend preserves the original.
    resp = client_a.post(
        reverse("transactions:wallet_update", args=[cash.id]),
        {
            "name": "เงินสดหลัก",
            "initial_balance": "9999.00",
            "currency": "THB",
            "icon": "bank:scb",
        },
        follow=True,
    )
    assert resp.status_code == 200
    cash.refresh_from_db()
    assert cash.name == "เงินสดหลัก"
    assert cash.icon == "bank:scb"
    assert cash.initial_balance == Decimal("79.62")


def test_delete_wallet_cascades_linked_records_and_isolates_users(
    client_a,
    client_b,
    user_a,
    user_a_wallets,
    user_a_expense_cat,
):
    cash, bank = user_a_wallets
    # Archive bank and attach tx (both src & dst), quick template, and recurring rule.
    bank.is_archived = True
    bank.save(update_fields=["is_archived"])

    Transaction.objects.create(
        wallet=bank,
        category=user_a_expense_cat,
        created_by=user_a,
        scope=Scope.PERSONAL,
        type=TransactionType.EXPENSE,
        amount=Decimal("100.00"),
        transaction_date=timezone.localdate(),
    )
    Transaction.objects.create(
        wallet=cash,
        destination_wallet=bank,
        created_by=user_a,
        scope=Scope.PERSONAL,
        type=TransactionType.TRANSFER,
        amount=Decimal("200.00"),
        transaction_date=timezone.localdate(),
    )
    QuickTemplate.objects.create(
        user=user_a,
        scope=Scope.PERSONAL,
        wallet=bank,
        category=user_a_expense_cat,
        title="ผูกกระเป๋าซ่อน",
        type=TransactionType.EXPENSE,
        default_amount=Decimal("50.00"),
    )
    RecurringRule.objects.create(
        user=user_a,
        scope=Scope.PERSONAL,
        wallet=bank,
        category=user_a_expense_cat,
        title="รายเดือนกระเป๋าซ่อน",
        type=TransactionType.EXPENSE,
        amount=Decimal("300.00"),
        frequency=Frequency.MONTHLY,
        day_of_month=1,
        next_run_date=datetime.date(2027, 1, 1),
    )

    # Another user cannot delete user_a's wallet.
    forbidden = client_b.post(reverse("transactions:wallet_delete", args=[bank.id]))
    assert forbidden.status_code == 403
    assert Wallet.objects.filter(id=bank.id).exists()

    # Owner deletes archived wallet along with all linked records.
    resp = client_a.post(
        reverse("transactions:wallet_delete", args=[bank.id]),
        follow=True,
    )
    assert resp.status_code == 200
    assert not Wallet.objects.filter(id=bank.id).exists()
    assert Transaction.objects.filter(created_by=user_a).count() == 0
    assert QuickTemplate.objects.filter(wallet_id=bank.id).count() == 0
    assert RecurringRule.objects.filter(wallet_id=bank.id).count() == 0
    assert "ลบกระเป๋า" in resp.content.decode("utf-8")


def test_reconcile_wallet_balance_positive_negative_and_zero(
    client_a,
    personal_ws_a,
    user_a,
    user_a_wallets,
):
    cash, _ = user_a_wallets
    cash.initial_balance = Decimal("750.00")
    cash.save(update_fields=["initial_balance"])

    # Positive adjustment: 750 -> 1000 (+250 INCOME)
    resp_up = client_a.post(
        reverse("transactions:wallet_reconcile", args=[cash.id]),
        {"actual_balance": "1000.00", "note": "ตรวจนับเงินจริง"},
        follow=True,
    )
    assert resp_up.status_code == 200
    bal = {r["wallet"].id: r["balance"] for r in get_wallet_balances(personal_ws_a, user_a)}
    assert bal[cash.id] == Decimal("1000.00")

    # Negative adjustment: 1000 -> 500 (-500 EXPENSE)
    resp_down = client_a.post(
        reverse("transactions:wallet_reconcile", args=[cash.id]),
        {"actual_balance": "500.00"},
        follow=True,
    )
    assert resp_down.status_code == 200
    bal = {r["wallet"].id: r["balance"] for r in get_wallet_balances(personal_ws_a, user_a)}
    assert bal[cash.id] == Decimal("500.00")
    assert Transaction.objects.filter(wallet=cash).count() == 2

    # Zero diff: no extra transaction created
    resp_same = client_a.post(
        reverse("transactions:wallet_reconcile", args=[cash.id]),
        {"actual_balance": "500.00"},
        follow=True,
    )
    assert resp_same.status_code == 200
    assert Transaction.objects.filter(wallet=cash).count() == 2
    assert "ยอดตรงกับบัญชีจริงแล้ว" in resp_same.content.decode("utf-8")


def test_archived_wallet_blocks_new_tx_and_quick_add_and_dashboard_note(
    client_a,
    personal_ws_a,
    user_a,
    user_a_wallets,
    user_a_expense_cat,
    user_a_income_cat,
):
    cash, bank = user_a_wallets
    cash.initial_balance = Decimal("1000.00")
    cash.save(update_fields=["initial_balance"])
    bank.initial_balance = Decimal("500.00")
    bank.is_archived = True
    bank.save(update_fields=["initial_balance", "is_archived"])

    # Cannot record new tx on archived wallet
    with pytest.raises(ValidationError):
        TransactionService.create_transaction(
            personal_ws_a,
            user_a,
            tx_type=TransactionType.EXPENSE,
            amount=Decimal("20.00"),
            wallet=bank,
            category=user_a_expense_cat,
            transaction_date=timezone.localdate(),
        )

    # Cannot reconcile archived wallet
    with pytest.raises(ValidationError):
        TransactionService.reconcile_wallet_balance(
            personal_ws_a, user_a, bank.id, Decimal("600.00")
        )

    # Cannot execute QuickTemplate pointing at archived wallet
    tpl = QuickTemplate.objects.create(
        user=user_a,
        scope=Scope.PERSONAL,
        wallet=bank,
        category=user_a_expense_cat,
        title="กาแฟซ่อน",
        type=TransactionType.EXPENSE,
        default_amount=Decimal("60.00"),
    )
    with pytest.raises(ValidationError):
        TransactionService.execute_quick_template(personal_ws_a, user_a, tpl.id)

    # Category type must match tx_type
    with pytest.raises(ValidationError):
        TransactionService.create_transaction(
            personal_ws_a,
            user_a,
            tx_type=TransactionType.INCOME,
            amount=Decimal("100.00"),
            wallet=cash,
            category=user_a_expense_cat,
            transaction_date=timezone.localdate(),
        )
    with pytest.raises(ValidationError):
        TransactionService.create_transaction(
            personal_ws_a,
            user_a,
            tx_type=TransactionType.EXPENSE,
            amount=Decimal("100.00"),
            wallet=cash,
            category=user_a_income_cat,
            transaction_date=timezone.localdate(),
        )

    # Dashboard shows active total 1,000.00 and notes 1 archived wallet (500.00)
    summary = get_dashboard_summary(personal_ws_a, user_a)
    assert summary["total_balance"] == Decimal("1000.00")
    assert summary["archived_wallet_count"] == 1
    assert summary["archived_balance_total"] == Decimal("500.00")

    dash_html = client_a.get(reverse("analytics:dashboard")).content.decode("utf-8")
    assert "ไม่รวมกระเป๋าที่ซ่อน 1 ใบ" in dash_html
    assert "500.00" in dash_html

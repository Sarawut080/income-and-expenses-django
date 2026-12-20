"""Authentication, workspace isolation, and RBAC permission tests."""

from __future__ import annotations

import datetime
from decimal import Decimal

import pytest
from django.test import Client
from django.urls import reverse

from apps.accounts.models import Scope
from apps.households.middleware import SESSION_KEY
from apps.transactions.models import (
    Category,
    CategoryType,
    QuickTemplate,
    Transaction,
    TransactionType,
    Wallet,
)

pytestmark = pytest.mark.django_db


def test_unauthenticated_redirects_to_login(client):
    protected_urls = [
        reverse("analytics:dashboard"),
        reverse("analytics:calendar"),
        reverse("transactions:list"),
        reverse("transactions:wallets_budgets"),
        reverse("transactions:recurring"),
        reverse("households:manage"),
        reverse("accounts:settings"),
    ]
    login_url = reverse("accounts:login")
    for url in protected_urls:
        resp = client.get(url)
        assert resp.status_code == 302, f"Expected redirect for {url}"
        assert login_url in resp["Location"]


def test_user_b_cannot_access_user_a_personal_resources(
    client_b,
    user_a,
    user_a_wallets,
    user_a_expense_cat,
):
    cash_a, _ = user_a_wallets
    tx_a = Transaction.objects.create(
        wallet=cash_a,
        category=user_a_expense_cat,
        created_by=user_a,
        scope=Scope.PERSONAL,
        type=TransactionType.EXPENSE,
        amount=Decimal("100.00"),
        transaction_date=datetime.date.today(),
        note="ลับของอลิซ",
    )
    tpl_a = QuickTemplate.objects.filter(scope=Scope.PERSONAL, user=user_a).first()

    # Transaction list does not leak user_a's transaction
    list_resp = client_b.get(reverse("transactions:list"))
    assert list_resp.status_code == 200
    assert "ลับของอลิซ" not in list_resp.content.decode()

    # Cannot edit or delete user_a's transaction
    assert client_b.get(reverse("transactions:update", args=[tx_a.id])).status_code == 403
    assert client_b.post(
        reverse("transactions:update", args=[tx_a.id]),
        data={
            "type": TransactionType.EXPENSE,
            "amount": "1.00",
            "wallet": cash_a.id,
            "category": user_a_expense_cat.id,
            "transaction_date": datetime.date.today().isoformat(),
        },
    ).status_code == 403
    assert client_b.post(reverse("transactions:delete", args=[tx_a.id])).status_code == 403
    assert Transaction.objects.filter(id=tx_a.id).exists()

    # Cannot edit or archive user_a's wallet
    assert client_b.post(
        reverse("transactions:wallet_update", args=[cash_a.id]),
        data={
            "name": "โดนแก้",
            "initial_balance": "0.00",
            "currency": "THB",
            "icon": "wallet",
        },
    ).status_code == 403
    assert (
        client_b.post(reverse("transactions:wallet_archive", args=[cash_a.id])).status_code == 403
    )

    # Cannot delete user_a's category
    assert client_b.post(
        reverse("transactions:category_delete", args=[user_a_expense_cat.id])
    ).status_code == 403
    assert Category.objects.filter(id=user_a_expense_cat.id).exists()

    # Cannot trigger or delete user_a's quick template
    assert client_b.post(reverse("transactions:quick_add", args=[tpl_a.id])).status_code == 403
    assert client_b.post(reverse("transactions:quick_delete", args=[tpl_a.id])).status_code == 403
    assert QuickTemplate.objects.filter(id=tpl_a.id).exists()


def test_non_member_cannot_switch_or_write_to_household(
    client_b,
    user_a,
    user_b,
    household,
):
    hh_wallet = Wallet.objects.filter(scope=Scope.HOUSEHOLD, household=household).first()
    hh_cat = Category.objects.filter(
        scope=Scope.HOUSEHOLD, household=household, type=CategoryType.EXPENSE
    ).first()
    hh_tpl = QuickTemplate.objects.create(
        user=user_a,
        household=household,
        scope=Scope.HOUSEHOLD,
        wallet=hh_wallet,
        category=hh_cat,
        title="น้ำบ้าน",
        type=TransactionType.EXPENSE,
        default_amount=Decimal("20.00"),
    )

    # Cannot switch session to household H
    switch_resp = client_b.post(
        reverse("households:switch"),
        data={"workspace": f"household:{household.id}"},
    )
    assert switch_resp.status_code == 403

    # Stale/tampered session falls back to personal workspace
    session = client_b.session
    session[SESSION_KEY] = f"household:{household.id}"
    session.save()
    dash_resp = client_b.get(reverse("analytics:dashboard"))
    assert dash_resp.status_code == 200
    assert client_b.session[SESSION_KEY] == "personal"

    # Cannot create transaction using household wallet/category
    create_resp = client_b.post(
        reverse("transactions:create"),
        data={
            "type": TransactionType.EXPENSE,
            "amount": "50.00",
            "wallet": hh_wallet.id,
            "category": hh_cat.id,
            "transaction_date": datetime.date.today().isoformat(),
            "note": "แอบเพิ่ม",
        },
    )
    assert create_resp.status_code == 403
    assert not Transaction.objects.filter(note="แอบเพิ่ม").exists()

    # Cannot trigger household quick template
    assert client_b.post(reverse("transactions:quick_add", args=[hh_tpl.id])).status_code == 403


def test_non_owner_member_cannot_regenerate_code_or_remove_other_member(
    household,
    user_a,
    user_c,
    hh_member_c,
):
    client_c = Client()
    client_c.force_login(user_c)

    old_code = household.invite_code
    regen_resp = client_c.post(reverse("households:regenerate_code", args=[household.id]))
    assert regen_resp.status_code == 403
    household.refresh_from_db()
    assert household.invite_code == old_code

    remove_resp = client_c.post(
        reverse("households:remove_member", args=[household.id, user_a.id])
    )
    assert remove_resp.status_code == 403
    assert household.members.filter(user=user_a).exists()

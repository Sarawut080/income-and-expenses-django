"""Regression tests for wallet/bank icons, calendar filter, zoom prevention, and toast feedback."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Scope
from apps.analytics.services import get_monthly_calendar
from apps.transactions.forms import CategoryForm, WalletForm
from apps.transactions.icons import THAI_BANK_LIST
from apps.transactions.models import QuickTemplate, Wallet

pytestmark = pytest.mark.django_db

BASE_DIR = Path(__file__).resolve().parent.parent


def test_all_thai_bank_svgs_exist_locally():
    for bank in THAI_BANK_LIST:
        svg_file = BASE_DIR / "static" / bank.svg_path
        assert svg_file.is_file(), f"Missing SVG asset for {bank.code}: {svg_file}"
        assert svg_file.stat().st_size > 100


def test_wallet_create_and_update_with_thai_bank_icon(client_a, user_a):
    resp = client_a.post(
        reverse("transactions:wallet_create"),
        {
            "name": "บัญชีกสิกรหลัก",
            "initial_balance": "1500.00",
            "currency": "THB",
            "icon": "bank:kbank",
        },
        follow=True,
    )
    assert resp.status_code == 200
    wallet = Wallet.objects.get(owner=user_a, name="บัญชีกสิกรหลัก")
    assert wallet.icon == "bank:kbank"

    html = resp.content.decode("utf-8")
    assert "icons/banks/kbank.svg" in html
    assert "ธนาคารกสิกรไทย (KBANK)" in html
    # Regression guard: raw Python tuple strings must never leak into icon attributes
    assert 'data-lucide="(' not in html
    assert 'data-lucide="(&#x27;' not in html
    assert 'value="(' not in html
    assert 'value="(&#x27;' not in html
    assert "(&#x27;wallet&#x27;," not in html
    assert "(&#x27;utensils&#x27;," not in html

    # Update wallet icon to SCB
    resp_edit = client_a.post(
        reverse("transactions:wallet_update", args=[wallet.id]),
        {
            "name": "บัญชีไทยพาณิชย์",
            "initial_balance": "2000.00",
            "currency": "THB",
            "icon": "bank:scb",
        },
        follow=True,
    )
    assert resp_edit.status_code == 200
    wallet.refresh_from_db()
    assert wallet.icon == "bank:scb"
    assert "icons/banks/scb.svg" in resp_edit.content.decode("utf-8")


def test_wallet_and_category_forms_sanitize_invalid_icon():
    wf = WalletForm(data={"name": "ทดสอบ", "icon": "bank:nonexistent"})
    assert wf.is_valid()
    assert wf.cleaned_data["icon"] == "wallet"

    cf = CategoryForm(data={"name": "ทดสอบ", "type": "EXPENSE", "icon": "invalid-xyz"})
    assert cf.is_valid()
    assert cf.cleaned_data["icon"] == "wallet"


def test_calendar_month_year_filter_and_today_button(client_a, personal_ws_a, user_a):
    resp = client_a.get(
        f"{reverse('analytics:calendar')}?year=2025&month=3",
        HTTP_HX_REQUEST="true",
        HTTP_HX_TARGET="calendar-grid-container",
    )
    assert resp.status_code == 200
    html = resp.content.decode("utf-8")
    assert 'name="month"' in html
    assert 'name="year"' in html
    assert "appearance-none rounded-none border-0 bg-transparent" in html
    assert '<option value="3" selected>' in html
    assert '<option value="2025" selected>2568</option>' in html
    assert "วันนี้" in html

    # Far year is still included in year_choices
    cal = get_monthly_calendar(personal_ws_a, user_a, 2018, 6)
    years = [y for y, _ in cal["year_choices"]]
    assert 2018 in years
    assert cal["is_current_month"] is False


def test_save_and_quick_add_return_descriptive_toast(
    client_a,
    user_a,
    user_a_wallets,
    user_a_expense_cat,
):
    cash, _ = user_a_wallets
    resp_create = client_a.post(
        reverse("transactions:create"),
        {
            "type": "EXPENSE",
            "amount": "160.00",
            "wallet": cash.id,
            "category": user_a_expense_cat.id,
            "transaction_date": timezone.localdate().isoformat(),
            "note": "แชร์ค่าอาหาร",
        },
        HTTP_HX_REQUEST="true",
    )
    assert resp_create.status_code == 200
    payload = json.loads(resp_create["HX-Trigger"])
    assert payload["txUpdated"] is True
    assert payload["closeNumpad"] is True
    assert "บันทึกแล้ว" in payload["showToast"]["message"]
    assert "160.00" in payload["showToast"]["message"]

    tpl = QuickTemplate.objects.filter(scope=Scope.PERSONAL, user=user_a).first()
    resp_quick = client_a.post(
        reverse("transactions:quick_add", args=[tpl.id]),
        HTTP_HX_REQUEST="true",
    )
    assert resp_quick.status_code == 200
    q_payload = json.loads(resp_quick["HX-Trigger"])
    assert q_payload["txUpdated"] is True
    assert "บันทึกแล้ว" in q_payload["showToast"]["message"]
    assert tpl.title in q_payload["showToast"]["message"]
    assert f"{Decimal(tpl.default_amount):,.2f}" in q_payload["showToast"]["message"]


def test_mobile_zoom_prevention_and_toast_wiring():
    css = (BASE_DIR / "static" / "css" / "app.css").read_text(encoding="utf-8")
    assert "touch-action: manipulation;" in css
    assert "font-size: 16px;" in css
    assert css.count("{") == css.count("}")

    js = (BASE_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    assert 'document.body.addEventListener("showToast"' in js
    assert "htmx:sendError" in js

    base_html = (BASE_DIR / "templates" / "base.html").read_text(encoding="utf-8")
    toast_section = base_html.split("Global Toast Container", 1)[1].split(
        '<script id="django-messages-data"', 1
    )[0]
    assert "<svg" in toast_section
    assert "data-lucide" not in toast_section


@pytest.mark.django_db
def test_login_form_post_works_with_username_case_insensitive_and_email(client, user_a):
    # Template must render the exact field name expected by LoginForm and prevent stale caching
    get_resp = client.get(reverse("accounts:login"))
    assert get_resp.status_code == 200
    assert 'name="identifier"' in get_resp.content.decode("utf-8")
    assert "no-store" in get_resp.headers.get("Cache-Control", "")

    # Wrong password surfaces visible error message
    bad_resp = client.post(
        reverse("accounts:login"),
        {"identifier": user_a.username, "password": "wrong-password"},
    )
    assert bad_resp.status_code == 200
    assert "ไม่ถูกต้อง" in bad_resp.content.decode("utf-8")

    # Login by username (different case)
    resp_user = client.post(
        reverse("accounts:login"),
        {"identifier": user_a.username.upper(), "password": "password123"},
    )
    assert resp_user.status_code == 302
    assert resp_user["Location"] == reverse("analytics:dashboard")
    client.logout()

    # Backward-compatible legacy username field (stale cached form)
    resp_legacy = client.post(
        reverse("accounts:login"),
        {"username": user_a.username, "password": "password123"},
    )
    assert resp_legacy.status_code == 302
    assert resp_legacy["Location"] == reverse("analytics:dashboard")
    client.logout()

    # Login by email (different case)
    resp_email = client.post(
        reverse("accounts:login"),
        {"identifier": user_a.email.upper(), "password": "password123"},
    )
    assert resp_email.status_code == 302
    assert resp_email["Location"] == reverse("analytics:dashboard")

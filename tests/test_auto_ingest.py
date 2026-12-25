"""Tests for Thai bank SMS/notification/slip parser, webhook API, and Auto-Ingest UI."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.accounts.models import Scope
from apps.transactions.ingest_service import IngestService
from apps.transactions.models import (
    CategoryType,
    IngestLog,
    IngestStatus,
    Transaction,
    Wallet,
)
from apps.transactions.parsers import parse_thai_notification, parse_thai_slip_qr

pytestmark = pytest.mark.django_db


def test_parse_thai_bank_sms_notifications_and_ignore_otp():
    # KBANK expense (must ignore remaining balance)
    p1 = parse_thai_notification(
        "บัญชี xxx-x-x1234-x เงินออก 120.50 บาท คงเหลือ 4,500.00 บาท",
        title="KBank",
    )
    assert p1 is not None
    assert p1.tx_type == CategoryType.EXPENSE
    assert p1.amount == Decimal("120.50")
    assert p1.bank_code == "kbank"

    # SCB income
    p2 = parse_thai_notification(
        "SCB EASY: เงินเข้า 2,500.00 บ. จากพร้อมเพย์ ยอดคงเหลือ 10,000.00 บ.",
    )
    assert p2 is not None
    assert p2.tx_type == CategoryType.INCOME
    assert p2.amount == Decimal("2500.00")
    assert p2.bank_code == "scb"

    # Slip OCR text with merchant hint + ref + 0.00 fee
    slip_text = (
        "K PLUS\n"
        "โอนเงินสำเร็จ\n"
        "จำนวน: 85.00 บาท\n"
        "ค่าธรรมเนียม: 0.00 บาท\n"
        "ไปยัง: 7-Eleven สาขา 0123\n"
        "เลขที่รายการ: 014099123456ABC"
    )
    p3 = parse_thai_notification(slip_text, is_slip=True)
    assert p3 is not None
    assert p3.tx_type == CategoryType.EXPENSE
    assert p3.amount == Decimal("85.00")
    assert p3.bank_code == "kbank"
    assert p3.ref == "014099123456ABC"
    assert p3.category_hint == "อาหาร"

    # OTP / promo must be ignored
    assert parse_thai_notification("รหัส OTP ของคุณคือ 482910 ห้ามบอกผู้อื่น", title="KBank") is None


def test_parse_thai_slip_mini_qr_emvco():
    # Tag 00 -> subtags: 00=000001, 01=004 (KBANK), 02=20261225REF001
    sub = "0006000001" + "0103004" + "021420261225REF001"
    qr = f"00{len(sub):02d}{sub}5102TH"
    parsed = parse_thai_slip_qr(qr)
    assert parsed["bot_code"] == "004"
    assert parsed["bank_code"] == "kbank"
    assert parsed["ref"] == "20261225REF001"


def test_webhook_api_auth_autosave_bank_wallet_matching_and_dedupe(client, user_a):
    # Create a KBANK wallet so parser maps bank:kbank -> this wallet automatically
    kbank_wallet = Wallet.objects.create(
        name="กสิกรหลัก",
        scope=Scope.PERSONAL,
        owner=user_a,
        initial_balance=Decimal("1000.00"),
        icon="bank:kbank",
    )
    token_obj = IngestService.get_or_create_token(user_a)
    assert token_obj.auto_save is True

    url = reverse("transactions:api_ingest_notification")

    # Missing/wrong token -> 401
    unauth = client.post(
        url,
        data=json.dumps({"text": "เงินออก 50 บาท"}),
        content_type="application/json",
    )
    assert unauth.status_code == 401

    bad = client.post(
        url,
        data=json.dumps({"text": "เงินออก 50 บาท"}),
        content_type="application/json",
        HTTP_AUTHORIZATION="Bearer wrong-token",
    )
    assert bad.status_code == 401

    # Valid KBank SMS -> auto-saved to KBANK wallet
    payload = {
        "source": "ios_sms",
        "title": "KBank",
        "text": "เงินออก 120.00 บาท คงเหลือ 880.00 บาท",
    }
    ok_resp = client.post(
        url,
        data=json.dumps(payload),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {token_obj.token}",
    )
    assert ok_resp.status_code == 200
    data = ok_resp.json()
    assert data["ok"] is True
    assert data["status"] == IngestStatus.SAVED
    assert data["wallet"] == "กสิกรหลัก"
    assert data["amount"] == "120.00"

    tx = Transaction.objects.get(id=data["transaction_id"])
    assert tx.wallet_id == kbank_wallet.id
    assert tx.is_auto_generated is True
    assert tx.amount == Decimal("120.00")

    # Re-sending identical notification within window -> DUPLICATE (no second tx)
    dup_resp = client.post(
        url,
        data=json.dumps(payload),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {token_obj.token}",
    )
    assert dup_resp.status_code == 200
    assert dup_resp.json()["status"] == IngestStatus.DUPLICATE
    assert Transaction.objects.filter(wallet=kbank_wallet).count() == 1


def test_slip_endpoint_pending_mode_approve_dismiss_and_isolation(
    client,
    client_a,
    client_b,
    user_a,
):
    token_obj = IngestService.get_or_create_token(user_a)
    token_obj.auto_save = False
    token_obj.save(update_fields=["auto_save"])

    slip_url = reverse("transactions:api_ingest_slip")
    resp = client.post(
        slip_url,
        data=json.dumps(
            {
                "source": "ios_slip",
                "text": "SCB EASY\nโอนเงินสำเร็จ\nจำนวน 350.00 บาท\nรหัสอ้างอิง SCB20261225001",
            }
        ),
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {token_obj.token}",
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == IngestStatus.PENDING
    assert Transaction.objects.filter(created_by=user_a).count() == 0

    log_id = body["log_id"]

    # User B cannot approve or dismiss User A's pending log
    approve_url = reverse("transactions:auto_ingest_approve", args=[log_id])
    dismiss_url = reverse("transactions:auto_ingest_dismiss", args=[log_id])
    assert client_b.post(approve_url).status_code == 403
    assert client_b.post(dismiss_url).status_code == 403

    # User A approves pending log -> creates Transaction
    approve_resp = client_a.post(
        reverse("transactions:auto_ingest_approve", args=[log_id]),
        follow=True,
    )
    assert approve_resp.status_code == 200
    log = IngestLog.objects.get(id=log_id)
    assert log.status == IngestStatus.SAVED
    assert log.transaction is not None
    assert log.transaction.amount == Decimal("350.00")


def test_auto_ingest_page_and_web_preview(client_a):
    page = client_a.get(reverse("transactions:auto_ingest"))
    assert page.status_code == 200
    html = page.content.decode("utf-8")
    assert "iOS Shortcuts" in html
    assert "api/ingest/notification/" in html
    assert "api/ingest/slip/" in html

    preview_resp = client_a.post(
        reverse("transactions:auto_ingest_test"),
        {
            "mode": "sms",
            "raw_title": "KBank",
            "raw_text": "เงินออก 95.00 บาท คงเหลือ 1,000.00 บาท",
            "action": "preview",
        },
        follow=True,
    )
    assert preview_resp.status_code == 200
    assert "95.00" in preview_resp.content.decode("utf-8")

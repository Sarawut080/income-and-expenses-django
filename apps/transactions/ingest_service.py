"""Service layer for automated SMS, notification, and slip ingestion."""

from __future__ import annotations

import datetime
import hashlib
import hmac
from dataclasses import dataclass

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Scope
from apps.households.middleware import make_personal_workspace
from apps.transactions.models import (
    Category,
    CategoryType,
    IngestLog,
    IngestStatus,
    Transaction,
    Wallet,
    WebhookToken,
    generate_webhook_token,
)
from apps.transactions.parsers import ParsedNotification, parse_thai_notification
from apps.transactions.services import TransactionService


@dataclass(frozen=True)
class IngestResult:
    status: str
    message: str
    log: IngestLog | None = None
    transaction: Transaction | None = None
    parsed: ParsedNotification | None = None
    matched_wallet: Wallet | None = None
    matched_category: Category | None = None


class IngestService:
    """Authenticate, parse, deduplicate, and record automated bank notifications & slips."""

    DEDUPE_WINDOW_MINUTES = 5

    @staticmethod
    def get_or_create_token(user) -> WebhookToken:
        token_obj, created = WebhookToken.objects.select_related(
            "default_wallet",
            "default_expense_category",
            "default_income_category",
        ).get_or_create(user=user)
        if created or not token_obj.default_wallet_id:
            changed_fields: list[str] = []
            if not token_obj.default_wallet_id:
                wallet = (
                    Wallet.objects.filter(
                        scope=Scope.PERSONAL,
                        owner=user,
                        household__isnull=True,
                        is_archived=False,
                    )
                    .order_by("id")
                    .first()
                )
                if wallet:
                    token_obj.default_wallet = wallet
                    changed_fields.append("default_wallet")
            if not token_obj.default_expense_category_id:
                exp_cat = (
                    Category.objects.filter(
                        scope=Scope.PERSONAL,
                        owner=user,
                        household__isnull=True,
                        type=CategoryType.EXPENSE,
                    )
                    .order_by("id")
                    .first()
                )
                if exp_cat:
                    token_obj.default_expense_category = exp_cat
                    changed_fields.append("default_expense_category")
            if not token_obj.default_income_category_id:
                inc_cat = (
                    Category.objects.filter(
                        scope=Scope.PERSONAL,
                        owner=user,
                        household__isnull=True,
                        type=CategoryType.INCOME,
                    )
                    .order_by("id")
                    .first()
                )
                if inc_cat:
                    token_obj.default_income_category = inc_cat
                    changed_fields.append("default_income_category")
            if changed_fields:
                token_obj.save(update_fields=changed_fields)
        return token_obj

    @staticmethod
    def rotate_token(user) -> WebhookToken:
        token_obj = IngestService.get_or_create_token(user)
        token_obj.token = generate_webhook_token()
        token_obj.save(update_fields=["token"])
        return token_obj

    @staticmethod
    def authenticate_bearer(auth_header: str) -> WebhookToken | None:
        header = (auth_header or "").strip()
        if not header.lower().startswith("bearer "):
            return None
        candidate = header[7:].strip()
        if not candidate:
            return None
        token_obj = (
            WebhookToken.objects.select_related(
                "user",
                "default_wallet",
                "default_expense_category",
                "default_income_category",
            )
            .filter(token=candidate, is_active=True, user__is_active=True)
            .first()
        )
        if not token_obj or not hmac.compare_digest(token_obj.token, candidate):
            return None
        return token_obj

    @staticmethod
    def _resolve_wallet(token_obj: WebhookToken, bank_code: str) -> Wallet | None:
        active_qs = Wallet.objects.filter(
            scope=Scope.PERSONAL,
            owner=token_obj.user,
            household__isnull=True,
            is_archived=False,
        )
        if bank_code:
            bank_wallet = active_qs.filter(icon=f"bank:{bank_code}").order_by("id").first()
            if bank_wallet:
                return bank_wallet
        if (
            token_obj.default_wallet
            and not token_obj.default_wallet.is_archived
            and token_obj.default_wallet.owner_id == token_obj.user_id
        ):
            return token_obj.default_wallet
        return active_qs.order_by("id").first()

    @staticmethod
    def _resolve_category(
        token_obj: WebhookToken,
        tx_type: str,
        category_hint: str,
    ) -> Category | None:
        cat_qs = Category.objects.filter(
            scope=Scope.PERSONAL,
            owner=token_obj.user,
            household__isnull=True,
            type=tx_type,
        )
        if category_hint:
            matched = cat_qs.filter(name__icontains=category_hint).order_by("id").first()
            if matched:
                return matched
        if tx_type == CategoryType.EXPENSE and token_obj.default_expense_category_id:
            if token_obj.default_expense_category.type == CategoryType.EXPENSE:
                return token_obj.default_expense_category
        if tx_type == CategoryType.INCOME and token_obj.default_income_category_id:
            if token_obj.default_income_category.type == CategoryType.INCOME:
                return token_obj.default_income_category
        return cat_qs.order_by("id").first()

    @staticmethod
    def _compute_dedupe_hash(user_id: int, parsed: ParsedNotification, raw_text: str) -> str:
        if parsed.ref:
            key = f"{user_id}:ref:{parsed.bank_code}:{parsed.ref}"
        else:
            norm = " ".join(raw_text.lower().split())[:120]
            key = f"{user_id}:{parsed.bank_code}:{parsed.tx_type}:{parsed.amount}:{norm}"
        return hashlib.sha256(key.encode("utf-8")).hexdigest()

    @staticmethod
    def _is_duplicate(user_id: int, dedupe_hash: str, has_ref: bool) -> bool:
        qs = IngestLog.objects.filter(
            user_id=user_id,
            dedupe_hash=dedupe_hash,
            status__in=[IngestStatus.SAVED, IngestStatus.PENDING],
        )
        if not has_ref:
            cutoff = timezone.now() - datetime.timedelta(
                minutes=IngestService.DEDUPE_WINDOW_MINUTES
            )
            qs = qs.filter(created_at__gte=cutoff)
        return qs.exists()

    @staticmethod
    @transaction.atomic
    def ingest(
        token_obj: WebhookToken,
        *,
        raw_text: str,
        raw_title: str = "",
        source: str = "webhook",
        qr_payload: str = "",
        is_slip: bool = False,
        dry_run: bool = False,
    ) -> IngestResult:
        parsed = parse_thai_notification(
            raw_text,
            title=raw_title,
            source=source,
            qr_payload=qr_payload,
            is_slip=is_slip,
        )

        if parsed is None:
            if dry_run:
                return IngestResult(
                    status=IngestStatus.IGNORED,
                    message="ไม่พบรายการเงินเข้า/ออกในข้อความนี้",
                )
            raw_hash = hashlib.sha256(
                f"{token_obj.user_id}:ignored:{raw_text[:120]}".encode()
            ).hexdigest()
            log = IngestLog.objects.create(
                user=token_obj.user,
                source=(source or "webhook")[:40],
                raw_title=(raw_title or "")[:160],
                raw_text=raw_text or "",
                dedupe_hash=raw_hash,
                status=IngestStatus.IGNORED,
                error_message="ไม่พบยอดเงินหรือคำสำคัญธุรกรรม",
            )
            token_obj.last_used_at = timezone.now()
            token_obj.save(update_fields=["last_used_at"])
            return IngestResult(
                status=IngestStatus.IGNORED,
                message="ข้ามรายการที่ไม่ใช่ธุรกรรม",
                log=log,
            )

        wallet = IngestService._resolve_wallet(token_obj, parsed.bank_code)
        category = IngestService._resolve_category(
            token_obj, parsed.tx_type, parsed.category_hint
        )

        if dry_run:
            return IngestResult(
                status="PREVIEW",
                message="อ่านข้อมูลสำเร็จ",
                parsed=parsed,
                matched_wallet=wallet,
                matched_category=category,
            )

        token_obj.last_used_at = timezone.now()
        token_obj.save(update_fields=["last_used_at"])

        dedupe_hash = IngestService._compute_dedupe_hash(token_obj.user_id, parsed, raw_text)
        if IngestService._is_duplicate(token_obj.user_id, dedupe_hash, has_ref=bool(parsed.ref)):
            log = IngestLog.objects.create(
                user=token_obj.user,
                source=(source or "webhook")[:40],
                raw_title=(raw_title or "")[:160],
                raw_text=raw_text,
                dedupe_hash=dedupe_hash,
                parsed_type=parsed.tx_type,
                parsed_amount=parsed.amount,
                parsed_bank_code=parsed.bank_code,
                parsed_note=parsed.note,
                parsed_ref=parsed.ref,
                status=IngestStatus.DUPLICATE,
            )
            return IngestResult(
                status=IngestStatus.DUPLICATE,
                message="รายการซ้ำ ระบบข้ามให้อัตโนมัติ",
                log=log,
                parsed=parsed,
                matched_wallet=wallet,
                matched_category=category,
            )

        if not token_obj.auto_save:
            log = IngestLog.objects.create(
                user=token_obj.user,
                source=(source or "webhook")[:40],
                raw_title=(raw_title or "")[:160],
                raw_text=raw_text,
                dedupe_hash=dedupe_hash,
                parsed_type=parsed.tx_type,
                parsed_amount=parsed.amount,
                parsed_bank_code=parsed.bank_code,
                parsed_note=parsed.note,
                parsed_ref=parsed.ref,
                status=IngestStatus.PENDING,
            )
            return IngestResult(
                status=IngestStatus.PENDING,
                message="เก็บไว้ในกล่องรอตรวจสอบแล้ว",
                log=log,
                parsed=parsed,
                matched_wallet=wallet,
                matched_category=category,
            )

        if not wallet or not category:
            log = IngestLog.objects.create(
                user=token_obj.user,
                source=(source or "webhook")[:40],
                raw_title=(raw_title or "")[:160],
                raw_text=raw_text,
                dedupe_hash=dedupe_hash,
                parsed_type=parsed.tx_type,
                parsed_amount=parsed.amount,
                parsed_bank_code=parsed.bank_code,
                parsed_note=parsed.note,
                parsed_ref=parsed.ref,
                status=IngestStatus.FAILED,
                error_message="ไม่พบกระเป๋าหรือหมวดหมู่ที่ใช้งานได้",
            )
            return IngestResult(
                status=IngestStatus.FAILED,
                message="ไม่พบกระเป๋าหรือหมวดหมู่ที่ใช้งานได้",
                log=log,
                parsed=parsed,
            )

        ws = make_personal_workspace()
        tx, _ = TransactionService.create_transaction(
            ws,
            token_obj.user,
            tx_type=parsed.tx_type,
            amount=parsed.amount,
            wallet=wallet,
            category=category,
            transaction_date=parsed.occurred_date,
            note=parsed.note,
            is_auto_generated=True,
        )
        log = IngestLog.objects.create(
            user=token_obj.user,
            source=(source or "webhook")[:40],
            raw_title=(raw_title or "")[:160],
            raw_text=raw_text,
            dedupe_hash=dedupe_hash,
            parsed_type=parsed.tx_type,
            parsed_amount=parsed.amount,
            parsed_bank_code=parsed.bank_code,
            parsed_note=parsed.note,
            parsed_ref=parsed.ref,
            status=IngestStatus.SAVED,
            transaction=tx,
        )
        sign = "+" if parsed.tx_type == CategoryType.INCOME else "-"
        return IngestResult(
            status=IngestStatus.SAVED,
            message=f"บันทึกอัตโนมัติแล้ว · {sign}{parsed.amount:,.2f} ฿ ({wallet.name})",
            log=log,
            transaction=tx,
            parsed=parsed,
            matched_wallet=wallet,
            matched_category=category,
        )

    @staticmethod
    @transaction.atomic
    def approve_pending(
        user,
        log_id: int,
        *,
        wallet_id: int | None = None,
        category_id: int | None = None,
    ) -> Transaction:
        log = IngestLog.objects.filter(id=log_id, user=user).first()
        if not log:
            raise PermissionDenied("ไม่มีสิทธิ์เข้าถึง")
        if log.status != IngestStatus.PENDING or not log.parsed_amount or not log.parsed_type:
            raise ValidationError("รายการนี้ไม่ได้อยู่ในสถานะรอตรวจสอบ")

        token_obj = IngestService.get_or_create_token(user)
        ws = make_personal_workspace()

        wallet = (
            Wallet.objects.filter(
                id=wallet_id,
                scope=Scope.PERSONAL,
                owner=user,
                household__isnull=True,
                is_archived=False,
            ).first()
            if wallet_id
            else IngestService._resolve_wallet(token_obj, log.parsed_bank_code)
        )
        if not wallet:
            raise ValidationError("ไม่พบกระเป๋าเงินที่ใช้งานได้")

        category = (
            Category.objects.filter(
                id=category_id,
                scope=Scope.PERSONAL,
                owner=user,
                household__isnull=True,
                type=log.parsed_type,
            ).first()
            if category_id
            else IngestService._resolve_category(token_obj, log.parsed_type, "")
        )
        if not category:
            raise ValidationError("ไม่พบหมวดหมู่ที่ตรงประเภท")

        tx, _ = TransactionService.create_transaction(
            ws,
            user,
            tx_type=log.parsed_type,
            amount=log.parsed_amount,
            wallet=wallet,
            category=category,
            transaction_date=timezone.localdate(),
            note=log.parsed_note or "รับจากแจ้งเตือน",
            is_auto_generated=True,
        )
        log.status = IngestStatus.SAVED
        log.transaction = tx
        log.save(update_fields=["status", "transaction"])
        return tx

    @staticmethod
    @transaction.atomic
    def dismiss_pending(user, log_id: int) -> None:
        log = IngestLog.objects.filter(id=log_id, user=user).first()
        if not log:
            raise PermissionDenied("ไม่มีสิทธิ์เข้าถึง")
        if log.status == IngestStatus.PENDING:
            log.status = IngestStatus.IGNORED
            log.save(update_fields=["status"])

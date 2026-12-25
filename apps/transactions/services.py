"""Domain services for transactions, budgets, quick templates, and recurring rules."""

from __future__ import annotations

import calendar
import datetime
from dataclasses import dataclass
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.accounts.models import Scope
from apps.transactions.models import (
    Category,
    CategoryType,
    Frequency,
    MonthlyBudget,
    NoSpendDay,
    QuickTemplate,
    RecurringRule,
    Transaction,
    TransactionType,
    Wallet,
)


@dataclass(frozen=True)
class BudgetAlert:
    level: str  # "warning" | "error"
    message: str
    percent: int
    spent: Decimal
    limit: Decimal


def _get_scoped_wallet(workspace, user, wallet_id: int) -> Wallet:
    if workspace.is_household:
        wallet = Wallet.objects.filter(
            id=wallet_id,
            scope=Scope.HOUSEHOLD,
            household=workspace.household,
        ).first()
    else:
        wallet = Wallet.objects.filter(
            id=wallet_id,
            scope=Scope.PERSONAL,
            owner=user,
            household__isnull=True,
        ).first()
    if not wallet:
        raise PermissionDenied("ไม่มีสิทธิ์เข้าถึง")
    return wallet


def _get_scoped_category(workspace, user, category_id: int) -> Category:
    if workspace.is_household:
        category = Category.objects.filter(
            id=category_id,
            scope=Scope.HOUSEHOLD,
            household=workspace.household,
        ).first()
    else:
        category = Category.objects.filter(
            id=category_id,
            scope=Scope.PERSONAL,
            owner=user,
            household__isnull=True,
        ).first()
    if not category:
        raise PermissionDenied("ไม่มีสิทธิ์เข้าถึง")
    return category


def _clear_no_spend_if_present(workspace, user, tx_date: datetime.date) -> None:
    if workspace.is_household:
        NoSpendDay.objects.filter(
            scope=Scope.HOUSEHOLD,
            household=workspace.household,
            date=tx_date,
        ).delete()
    else:
        NoSpendDay.objects.filter(
            scope=Scope.PERSONAL,
            user=user,
            household__isnull=True,
            date=tx_date,
        ).delete()


def _advance_date(
    current: datetime.date,
    frequency: str,
    day_of_month: int | None,
) -> datetime.date:
    if frequency == Frequency.DAILY:
        return current + datetime.timedelta(days=1)
    if frequency == Frequency.WEEKLY:
        return current + datetime.timedelta(days=7)
    # MONTHLY with end-of-month clamping.
    year = current.year
    month = current.month + 1
    if month > 12:
        month = 1
        year += 1
    desired_day = day_of_month or current.day
    last_day = calendar.monthrange(year, month)[1]
    return datetime.date(year, month, min(desired_day, last_day))


class TransactionService:
    """Workspace-isolated business logic for financial transactions."""

    @staticmethod
    def check_budget_alert(
        workspace,
        user,
        category: Category | None,
        tx_date: datetime.date,
    ) -> BudgetAlert | None:
        if not category or category.type != CategoryType.EXPENSE:
            return None

        month_key = tx_date.strftime("%Y-%m")
        if workspace.is_household:
            budget = MonthlyBudget.objects.filter(
                scope=Scope.HOUSEHOLD,
                household=workspace.household,
                category=category,
                month_key=month_key,
            ).first()
            tx_qs = Transaction.objects.filter(
                scope=Scope.HOUSEHOLD,
                household=workspace.household,
            )
        else:
            budget = MonthlyBudget.objects.filter(
                scope=Scope.PERSONAL,
                user=user,
                household__isnull=True,
                category=category,
                month_key=month_key,
            ).first()
            tx_qs = Transaction.objects.filter(
                scope=Scope.PERSONAL,
                created_by=user,
                household__isnull=True,
            )

        if not budget:
            return None

        last_day = calendar.monthrange(tx_date.year, tx_date.month)[1]
        start_date = datetime.date(tx_date.year, tx_date.month, 1)
        end_date = datetime.date(tx_date.year, tx_date.month, last_day)

        spent = tx_qs.filter(
            type=TransactionType.EXPENSE,
            category=category,
            transaction_date__range=(start_date, end_date),
        ).aggregate(total=Sum("amount", default=Decimal("0.00")))["total"]

        percent = (
            int((spent / budget.limit_amount) * Decimal("100"))
            if budget.limit_amount > 0
            else 0
        )
        if percent >= 100:
            return BudgetAlert(
                level="error",
                message=f"เกินงบ 100%: {category.name} ({percent}%)",
                percent=percent,
                spent=spent,
                limit=budget.limit_amount,
            )
        if percent >= 80:
            return BudgetAlert(
                level="warning",
                message=f"เกินงบ 80%: {category.name} ({percent}%)",
                percent=percent,
                spent=spent,
                limit=budget.limit_amount,
            )
        return None

    @staticmethod
    @transaction.atomic
    def create_transaction(
        workspace,
        user,
        *,
        tx_type: str,
        amount: Decimal,
        wallet: Wallet | int,
        transaction_date: datetime.date,
        category: Category | int | None = None,
        destination_wallet: Wallet | int | None = None,
        note: str = "",
        is_auto_generated: bool = False,
    ) -> tuple[Transaction, BudgetAlert | None]:
        if tx_type not in TransactionType.values:
            raise ValidationError("ประเภทรายการไม่ถูกต้อง")
        if amount is None or amount <= Decimal("0.00"):
            raise ValidationError("จำนวนเงินต้องมากกว่า 0")

        wallet_obj = (
            wallet
            if isinstance(wallet, Wallet)
            else _get_scoped_wallet(workspace, user, wallet)
        )
        wallet_obj = _get_scoped_wallet(workspace, user, wallet_obj.id)
        if wallet_obj.is_archived:
            raise ValidationError("กระเป๋านี้ถูกเก็บเข้าคลังแล้ว กู้คืนก่อนบันทึก")

        dest_obj = None
        cat_obj = None

        if tx_type == TransactionType.TRANSFER:
            if not destination_wallet:
                raise ValidationError("กรุณาเลือกกระเป๋าปลายทาง")
            dest_raw = (
                destination_wallet
                if isinstance(destination_wallet, Wallet)
                else _get_scoped_wallet(workspace, user, destination_wallet)
            )
            dest_obj = _get_scoped_wallet(workspace, user, dest_raw.id)
            if dest_obj.is_archived:
                raise ValidationError("กระเป๋าปลายทางถูกเก็บเข้าคลังแล้ว")
            if dest_obj.id == wallet_obj.id:
                raise ValidationError("กระเป๋าต้นทางและปลายทางต้องต่างกัน")
        else:
            if not category:
                raise ValidationError("กรุณาเลือกหมวดหมู่")
            cat_raw = (
                category
                if isinstance(category, Category)
                else _get_scoped_category(workspace, user, category)
            )
            cat_obj = _get_scoped_category(workspace, user, cat_raw.id)
            if cat_obj.type != tx_type:
                raise ValidationError("หมวดหมู่ไม่ตรงกับประเภทรายการ")

        tx = Transaction.objects.create(
            wallet=wallet_obj,
            destination_wallet=dest_obj,
            category=cat_obj,
            created_by=user,
            household=workspace.household if workspace.is_household else None,
            scope=Scope.HOUSEHOLD if workspace.is_household else Scope.PERSONAL,
            type=tx_type,
            amount=amount,
            transaction_date=transaction_date,
            note=(note or "").strip(),
            is_auto_generated=is_auto_generated,
        )

        alert = None
        if tx_type == TransactionType.EXPENSE:
            _clear_no_spend_if_present(workspace, user, transaction_date)
            alert = TransactionService.check_budget_alert(
                workspace,
                user,
                cat_obj,
                transaction_date,
            )

        return tx, alert

    @staticmethod
    @transaction.atomic
    def update_transaction(
        workspace,
        user,
        tx: Transaction,
        *,
        tx_type: str,
        amount: Decimal,
        wallet: Wallet | int,
        transaction_date: datetime.date,
        category: Category | int | None = None,
        destination_wallet: Wallet | int | None = None,
        note: str = "",
    ) -> tuple[Transaction, BudgetAlert | None]:
        TransactionService.verify_access(workspace, user, tx)
        if tx_type not in TransactionType.values:
            raise ValidationError("ประเภทรายการไม่ถูกต้อง")
        if amount is None or amount <= Decimal("0.00"):
            raise ValidationError("จำนวนเงินต้องมากกว่า 0")

        wallet_raw = (
            wallet
            if isinstance(wallet, Wallet)
            else _get_scoped_wallet(workspace, user, wallet)
        )
        wallet_obj = _get_scoped_wallet(workspace, user, wallet_raw.id)
        if wallet_obj.id != tx.wallet_id and wallet_obj.is_archived:
            raise ValidationError("กระเป๋านี้ถูกเก็บเข้าคลังแล้ว กู้คืนก่อนบันทึก")

        dest_obj = None
        cat_obj = None
        if tx_type == TransactionType.TRANSFER:
            if not destination_wallet:
                raise ValidationError("กรุณาเลือกกระเป๋าปลายทาง")
            dest_raw = (
                destination_wallet
                if isinstance(destination_wallet, Wallet)
                else _get_scoped_wallet(workspace, user, destination_wallet)
            )
            dest_obj = _get_scoped_wallet(workspace, user, dest_raw.id)
            if dest_obj.id != tx.destination_wallet_id and dest_obj.is_archived:
                raise ValidationError("กระเป๋าปลายทางถูกเก็บเข้าคลังแล้ว")
            if dest_obj.id == wallet_obj.id:
                raise ValidationError("กระเป๋าต้นทางและปลายทางต้องต่างกัน")
        else:
            if not category:
                raise ValidationError("กรุณาเลือกหมวดหมู่")
            cat_raw = (
                category
                if isinstance(category, Category)
                else _get_scoped_category(workspace, user, category)
            )
            cat_obj = _get_scoped_category(workspace, user, cat_raw.id)
            if cat_obj.type != tx_type:
                raise ValidationError("หมวดหมู่ไม่ตรงกับประเภทรายการ")

        tx.type = tx_type
        tx.amount = amount
        tx.wallet = wallet_obj
        tx.destination_wallet = dest_obj
        tx.category = cat_obj
        tx.transaction_date = transaction_date
        tx.note = (note or "").strip()
        tx.save()

        alert = None
        if tx_type == TransactionType.EXPENSE:
            _clear_no_spend_if_present(workspace, user, transaction_date)
            alert = TransactionService.check_budget_alert(
                workspace,
                user,
                cat_obj,
                transaction_date,
            )

        return tx, alert

    @staticmethod
    def verify_access(workspace, user, tx: Transaction) -> None:
        if workspace.is_household:
            if tx.scope != Scope.HOUSEHOLD or tx.household_id != workspace.household_id:
                raise PermissionDenied("ไม่มีสิทธิ์เข้าถึง")
        else:
            if (
                tx.scope != Scope.PERSONAL
                or tx.created_by_id != user.id
                or tx.household_id is not None
            ):
                raise PermissionDenied("ไม่มีสิทธิ์เข้าถึง")

    @staticmethod
    @transaction.atomic
    def delete_transaction(workspace, user, tx_id: int) -> None:
        tx = Transaction.objects.filter(id=tx_id).first()
        if not tx:
            raise ValidationError("ไม่พบรายการ")
        TransactionService.verify_access(workspace, user, tx)
        tx.delete()

    @staticmethod
    @transaction.atomic
    def execute_quick_template(
        workspace,
        user,
        template_id: int,
    ) -> tuple[Transaction, BudgetAlert | None]:
        if workspace.is_household:
            tpl = (
                QuickTemplate.objects.select_related("wallet", "category")
                .filter(id=template_id, scope=Scope.HOUSEHOLD, household=workspace.household)
                .first()
            )
        else:
            tpl = (
                QuickTemplate.objects.select_related("wallet", "category")
                .filter(
                    id=template_id,
                    scope=Scope.PERSONAL,
                    user=user,
                    household__isnull=True,
                )
                .first()
            )
        if not tpl:
            raise PermissionDenied("ไม่มีสิทธิ์เข้าถึง")

        return TransactionService.create_transaction(
            workspace,
            user,
            tx_type=tpl.type,
            amount=tpl.default_amount,
            wallet=tpl.wallet,
            category=tpl.category,
            transaction_date=timezone.localdate(),
            note=tpl.title,
        )

    @staticmethod
    @transaction.atomic
    def delete_wallet(workspace, user, wallet_id: int) -> dict:
        """Delete a wallet along with all transactions, quick templates, and recurring rules."""
        wallet = _get_scoped_wallet(workspace, user, wallet_id)
        wallet_name = wallet.name

        deleted_quick, _ = QuickTemplate.objects.filter(wallet=wallet).delete()
        deleted_recurring, _ = RecurringRule.objects.filter(wallet=wallet).delete()
        deleted_tx, _ = Transaction.objects.filter(
            Q(wallet=wallet) | Q(destination_wallet=wallet)
        ).delete()
        wallet.delete()
        return {
            "wallet_name": wallet_name,
            "deleted_tx": deleted_tx,
            "deleted_quick": deleted_quick,
            "deleted_recurring": deleted_recurring,
        }

    @staticmethod
    def _get_or_create_adjust_category(workspace, user, cat_type: str) -> Category:
        if workspace.is_household:
            cat, _ = Category.objects.get_or_create(
                scope=Scope.HOUSEHOLD,
                household=workspace.household,
                type=cat_type,
                name="ปรับยอด",
                defaults={
                    "owner": None,
                    "icon": "scale",
                    "color_hex": "#0F766E" if cat_type == CategoryType.INCOME else "#475569",
                    "is_system": True,
                },
            )
            return cat
        cat, _ = Category.objects.get_or_create(
            scope=Scope.PERSONAL,
            owner=user,
            household=None,
            type=cat_type,
            name="ปรับยอด",
            defaults={
                "icon": "scale",
                "color_hex": "#0F766E" if cat_type == CategoryType.INCOME else "#475569",
                "is_system": True,
            },
        )
        return cat

    @staticmethod
    @transaction.atomic
    def reconcile_wallet_balance(
        workspace,
        user,
        wallet_id: int,
        actual_balance: Decimal,
        note: str = "",
    ) -> tuple[Transaction | None, Decimal]:
        """Create an adjustment transaction so wallet balance matches actual_balance."""
        wallet = _get_scoped_wallet(workspace, user, wallet_id)
        if wallet.is_archived:
            raise ValidationError("กู้คืนกระเป๋าก่อนปรับยอด")

        out_agg = Transaction.objects.filter(wallet=wallet).aggregate(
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
        )
        transfer_in = Transaction.objects.filter(
            type=TransactionType.TRANSFER,
            destination_wallet=wallet,
        ).aggregate(total=Sum("amount", default=Decimal("0.00")))["total"]

        current_balance = (
            wallet.initial_balance
            + out_agg["income"]
            - out_agg["expense"]
            - out_agg["transfer_out"]
            + transfer_in
        )
        diff = actual_balance - current_balance
        if diff == Decimal("0.00"):
            return None, Decimal("0.00")

        tx_type = TransactionType.INCOME if diff > 0 else TransactionType.EXPENSE
        category = TransactionService._get_or_create_adjust_category(workspace, user, tx_type)
        tx = Transaction.objects.create(
            wallet=wallet,
            category=category,
            created_by=user,
            household=workspace.household if workspace.is_household else None,
            scope=Scope.HOUSEHOLD if workspace.is_household else Scope.PERSONAL,
            type=tx_type,
            amount=abs(diff),
            transaction_date=timezone.localdate(),
            note=(note or "").strip() or "ปรับยอดตามบัญชีจริง",
        )
        return tx, diff

    @staticmethod
    @transaction.atomic
    def toggle_no_spend_day(workspace, user, target_date: datetime.date) -> tuple[bool, str]:
        """Toggle NoSpendDay for target_date; block if expenses already exist on that date."""
        if workspace.is_household:
            existing = NoSpendDay.objects.filter(
                scope=Scope.HOUSEHOLD,
                household=workspace.household,
                date=target_date,
            ).first()
            has_expense = Transaction.objects.filter(
                scope=Scope.HOUSEHOLD,
                household=workspace.household,
                type=TransactionType.EXPENSE,
                transaction_date=target_date,
            ).exists()
        else:
            existing = NoSpendDay.objects.filter(
                scope=Scope.PERSONAL,
                user=user,
                household__isnull=True,
                date=target_date,
            ).first()
            has_expense = Transaction.objects.filter(
                scope=Scope.PERSONAL,
                created_by=user,
                household__isnull=True,
                type=TransactionType.EXPENSE,
                transaction_date=target_date,
            ).exists()

        if existing:
            existing.delete()
            return False, "ยกเลิกวันไม่ใช้จ่ายแล้ว"

        if has_expense:
            raise ValidationError("มีรายจ่ายในวันนี้แล้ว")

        NoSpendDay.objects.create(
            user=user,
            household=workspace.household if workspace.is_household else None,
            scope=Scope.HOUSEHOLD if workspace.is_household else Scope.PERSONAL,
            date=target_date,
        )
        return True, "บันทึกวันไม่ใช้จ่ายแล้ว"


class RecurringService:
    """Process due recurring income and expense rules safely with row locks."""

    @staticmethod
    @transaction.atomic
    def process_due_rules(as_of_date: datetime.date | None = None) -> int:
        cutoff = as_of_date or timezone.localdate()
        due_rules = list(
            RecurringRule.objects.select_for_update(of=("self",))
            .select_related("wallet", "category", "user", "household")
            .filter(is_active=True, next_run_date__lte=cutoff)
            .order_by("next_run_date", "id")
        )

        created_count = 0
        for rule in due_rules:
            # Guard against accidental runaway loops (max 366 catch-up runs per rule).
            runs = 0
            while rule.next_run_date <= cutoff and runs < 366:
                Transaction.objects.create(
                    wallet=rule.wallet,
                    destination_wallet=None,
                    category=rule.category,
                    created_by=rule.user,
                    household=rule.household if rule.scope == Scope.HOUSEHOLD else None,
                    scope=rule.scope,
                    type=rule.type,
                    amount=rule.amount,
                    transaction_date=rule.next_run_date,
                    note=rule.title,
                    is_auto_generated=True,
                )
                created_count += 1
                runs += 1
                rule.next_run_date = _advance_date(
                    rule.next_run_date,
                    rule.frequency,
                    rule.day_of_month,
                )
            rule.save(update_fields=["next_run_date"])

        return created_count

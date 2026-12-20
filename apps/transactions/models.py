from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.accounts.models import Scope
from apps.households.models import Household

__all__ = [
    "Scope",
    "TransactionType",
    "CategoryType",
    "Frequency",
    "Wallet",
    "Category",
    "Transaction",
    "QuickTemplate",
    "RecurringRule",
    "MonthlyBudget",
    "NoSpendDay",
]


class TransactionType(models.TextChoices):
    INCOME = "INCOME", "รายรับ"
    EXPENSE = "EXPENSE", "รายจ่าย"
    TRANSFER = "TRANSFER", "โอนย้าย"


class CategoryType(models.TextChoices):
    INCOME = "INCOME", "รายรับ"
    EXPENSE = "EXPENSE", "รายจ่าย"


class Frequency(models.TextChoices):
    DAILY = "DAILY", "ทุกวัน"
    WEEKLY = "WEEKLY", "ทุกสัปดาห์"
    MONTHLY = "MONTHLY", "ทุกเดือน"


class Wallet(models.Model):
    """Cash, bank, or shared household wallet."""

    name = models.CharField(max_length=100, verbose_name="ชื่อกระเป๋า")
    scope = models.CharField(
        max_length=16,
        choices=Scope.choices,
        default=Scope.PERSONAL,
        verbose_name="พื้นที่",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="wallets",
        verbose_name="เจ้าของ",
    )
    household = models.ForeignKey(
        Household,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="wallets",
        verbose_name="บ้าน",
    )
    initial_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        verbose_name="ยอดยกมา",
    )
    currency = models.CharField(max_length=3, default="THB", verbose_name="สกุลเงิน")
    icon = models.CharField(max_length=40, default="wallet", verbose_name="ไอคอน")
    is_archived = models.BooleanField(default=False, verbose_name="เก็บเข้าคลัง")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="วันที่สร้าง")

    class Meta:
        verbose_name = "กระเป๋าเงิน"
        verbose_name_plural = "กระเป๋าเงิน"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(scope=Scope.PERSONAL, owner__isnull=False, household__isnull=True)
                    | Q(scope=Scope.HOUSEHOLD, household__isnull=False)
                ),
                name="wallet_scope_owner_household_check",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class Category(models.Model):
    """Income or expense category with Lucide icon name and hex color."""

    name = models.CharField(max_length=100, verbose_name="ชื่อหมวดหมู่")
    type = models.CharField(
        max_length=16,
        choices=CategoryType.choices,
        verbose_name="ประเภท",
    )
    icon = models.CharField(max_length=40, default="wallet", verbose_name="ไอคอน")
    color_hex = models.CharField(max_length=7, default="#64748b", verbose_name="สี")
    is_system = models.BooleanField(default=False, verbose_name="หมวดหมู่ระบบ")
    scope = models.CharField(
        max_length=16,
        choices=Scope.choices,
        default=Scope.PERSONAL,
        verbose_name="พื้นที่",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="categories",
        verbose_name="เจ้าของ",
    )
    household = models.ForeignKey(
        Household,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="categories",
        verbose_name="บ้าน",
    )

    class Meta:
        verbose_name = "หมวดหมู่"
        verbose_name_plural = "หมวดหมู่"
        ordering = ["type", "name"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(scope=Scope.PERSONAL, owner__isnull=False, household__isnull=True)
                    | Q(scope=Scope.HOUSEHOLD, household__isnull=False)
                ),
                name="category_scope_owner_household_check",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class Transaction(models.Model):
    """Single income, expense, or inter-wallet transfer record."""

    wallet = models.ForeignKey(
        Wallet,
        on_delete=models.PROTECT,
        related_name="transactions",
        verbose_name="กระเป๋าต้นทาง",
    )
    destination_wallet = models.ForeignKey(
        Wallet,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="incoming_transfers",
        verbose_name="กระเป๋าปลายทาง",
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="transactions",
        verbose_name="หมวดหมู่",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="transactions",
        verbose_name="ผู้บันทึก",
    )
    household = models.ForeignKey(
        Household,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="transactions",
        verbose_name="บ้าน",
    )
    scope = models.CharField(
        max_length=16,
        choices=Scope.choices,
        default=Scope.PERSONAL,
        verbose_name="พื้นที่",
    )
    type = models.CharField(
        max_length=16,
        choices=TransactionType.choices,
        verbose_name="ประเภท",
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name="จำนวนเงิน",
    )
    transaction_date = models.DateField(verbose_name="วันที่ทำรายการ")
    note = models.TextField(blank=True, verbose_name="หมายเหตุ")
    is_auto_generated = models.BooleanField(default=False, verbose_name="สร้างอัตโนมัติ")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="เวลาที่บันทึก")

    class Meta:
        verbose_name = "รายการ"
        verbose_name_plural = "รายการ"
        ordering = ["-transaction_date", "-created_at"]
        indexes = [
            models.Index(
                fields=["household", "transaction_date"],
                name="idx_tx_hh_date",
            ),
            models.Index(
                fields=["created_by", "scope", "transaction_date"],
                name="idx_tx_user_scope_date",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="tx_amount_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(scope=Scope.PERSONAL, household__isnull=True)
                    | Q(scope=Scope.HOUSEHOLD, household__isnull=False)
                ),
                name="tx_scope_household_check",
            ),
            models.CheckConstraint(
                condition=(~Q(type=TransactionType.TRANSFER) | Q(destination_wallet__isnull=False)),
                name="tx_transfer_dest_required",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_type_display()} {self.amount} ({self.transaction_date})"


class QuickTemplate(models.Model):
    """One-tap preset for frequent income or expense entries."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="quick_templates",
        verbose_name="ผู้ใช้",
    )
    household = models.ForeignKey(
        Household,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="quick_templates",
        verbose_name="บ้าน",
    )
    scope = models.CharField(
        max_length=16,
        choices=Scope.choices,
        default=Scope.PERSONAL,
        verbose_name="พื้นที่",
    )
    wallet = models.ForeignKey(
        Wallet,
        on_delete=models.PROTECT,
        related_name="quick_templates",
        verbose_name="กระเป๋าเงิน",
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="quick_templates",
        verbose_name="หมวดหมู่",
    )
    title = models.CharField(max_length=80, verbose_name="ชื่อรายการด่วน")
    type = models.CharField(
        max_length=16,
        choices=CategoryType.choices,
        verbose_name="ประเภท",
    )
    default_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name="จำนวนเงินเริ่มต้น",
    )
    sort_order = models.PositiveIntegerField(default=0, verbose_name="ลำดับ")

    class Meta:
        verbose_name = "รายการด่วน"
        verbose_name_plural = "รายการด่วน"
        ordering = ["sort_order", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(default_amount__gt=0),
                name="quick_template_amount_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.title} ({self.default_amount})"


class RecurringRule(models.Model):
    """Scheduled recurring income or expense rule."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="recurring_rules",
        verbose_name="ผู้ใช้",
    )
    household = models.ForeignKey(
        Household,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="recurring_rules",
        verbose_name="บ้าน",
    )
    scope = models.CharField(
        max_length=16,
        choices=Scope.choices,
        default=Scope.PERSONAL,
        verbose_name="พื้นที่",
    )
    wallet = models.ForeignKey(
        Wallet,
        on_delete=models.PROTECT,
        related_name="recurring_rules",
        verbose_name="กระเป๋าเงิน",
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="recurring_rules",
        verbose_name="หมวดหมู่",
    )
    title = models.CharField(max_length=120, verbose_name="ชื่อรายการประจำ")
    type = models.CharField(
        max_length=16,
        choices=CategoryType.choices,
        verbose_name="ประเภท",
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name="จำนวนเงิน",
    )
    frequency = models.CharField(
        max_length=16,
        choices=Frequency.choices,
        verbose_name="ความถี่",
    )
    day_of_month = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name="วันที่ของเดือน",
    )
    next_run_date = models.DateField(verbose_name="รอบถัดไป")
    is_active = models.BooleanField(default=True, verbose_name="เปิดใช้งาน")

    class Meta:
        verbose_name = "รายการประจำ"
        verbose_name_plural = "รายการประจำ"
        ordering = ["next_run_date", "title"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="recurring_amount_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.title} ({self.get_frequency_display()})"


class MonthlyBudget(models.Model):
    """Monthly spending limit per category for personal or household scope."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="monthly_budgets",
        verbose_name="ผู้ใช้",
    )
    household = models.ForeignKey(
        Household,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="monthly_budgets",
        verbose_name="บ้าน",
    )
    scope = models.CharField(
        max_length=16,
        choices=Scope.choices,
        default=Scope.PERSONAL,
        verbose_name="พื้นที่",
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name="monthly_budgets",
        verbose_name="หมวดหมู่",
    )
    month_key = models.CharField(max_length=7, verbose_name="เดือน (YYYY-MM)")
    limit_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        verbose_name="งบประมาณ",
    )

    class Meta:
        verbose_name = "งบประมาณรายเดือน"
        verbose_name_plural = "งบประมาณรายเดือน"
        ordering = ["-month_key", "category__name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(limit_amount__gt=0),
                name="budget_limit_positive",
            ),
            models.UniqueConstraint(
                fields=["user", "category", "month_key"],
                condition=Q(scope=Scope.PERSONAL),
                name="uniq_personal_monthly_budget",
            ),
            models.UniqueConstraint(
                fields=["household", "category", "month_key"],
                condition=Q(scope=Scope.HOUSEHOLD),
                name="uniq_household_monthly_budget",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.category} {self.month_key}: {self.limit_amount}"


class NoSpendDay(models.Model):
    """Explicitly marked no-spend day for personal or household tracking."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="no_spend_days",
        verbose_name="ผู้ใช้",
    )
    household = models.ForeignKey(
        Household,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="no_spend_days",
        verbose_name="บ้าน",
    )
    scope = models.CharField(
        max_length=16,
        choices=Scope.choices,
        default=Scope.PERSONAL,
        verbose_name="พื้นที่",
    )
    date = models.DateField(verbose_name="วันที่")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="เวลาที่บันทึก")

    class Meta:
        verbose_name = "วันที่ไม่ใช้จ่าย"
        verbose_name_plural = "วันที่ไม่ใช้จ่าย"
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "date"],
                condition=Q(scope=Scope.PERSONAL),
                name="uniq_personal_no_spend_day",
            ),
            models.UniqueConstraint(
                fields=["household", "date"],
                condition=Q(scope=Scope.HOUSEHOLD),
                name="uniq_household_no_spend_day",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.date} ({self.scope})"

import secrets
import string
from decimal import Decimal

from django.conf import settings
from django.db import models

ALPHANUMERIC_UPPER = string.ascii_uppercase + string.digits


def generate_invite_code() -> str:
    """Generate an 8-character uppercase alphanumeric invite code."""
    return "".join(secrets.choice(ALPHANUMERIC_UPPER) for _ in range(8))


class HouseholdRole(models.TextChoices):
    OWNER = "OWNER", "เจ้าของบ้าน"
    MEMBER = "MEMBER", "สมาชิก"


class Household(models.Model):
    """Shared household workspace for tracking joint expenses and budgets."""

    name = models.CharField(max_length=120, verbose_name="ชื่อบ้าน")
    invite_code = models.CharField(
        max_length=16,
        unique=True,
        default=generate_invite_code,
        verbose_name="รหัสเชิญ",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="created_households",
        verbose_name="ผู้สร้าง",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="วันที่สร้าง")

    class Meta:
        verbose_name = "บ้าน"
        verbose_name_plural = "บ้าน"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.name


class HouseholdMember(models.Model):
    """Membership linking a user to a household with a role."""

    household = models.ForeignKey(
        Household,
        on_delete=models.CASCADE,
        related_name="members",
        verbose_name="บ้าน",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="household_memberships",
        verbose_name="ผู้ใช้",
    )
    role = models.CharField(
        max_length=16,
        choices=HouseholdRole.choices,
        default=HouseholdRole.MEMBER,
        verbose_name="บทบาท",
    )
    joined_at = models.DateTimeField(auto_now_add=True, verbose_name="วันที่เข้าร่วม")

    class Meta:
        verbose_name = "สมาชิกบ้าน"
        verbose_name_plural = "สมาชิกบ้าน"
        constraints = [
            models.UniqueConstraint(
                fields=["household", "user"],
                name="uniq_household_member",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} - {self.household} ({self.role})"


DEFAULT_HOUSEHOLD_WALLETS = [
    {"name": "กองกลาง", "icon": "landmark", "initial_balance": Decimal("0.00")},
    {"name": "เงินสดบ้าน", "icon": "banknote", "initial_balance": Decimal("0.00")},
]

DEFAULT_HOUSEHOLD_EXPENSE_CATEGORIES = [
    {"name": "ค่าอาหารส่วนกลาง", "icon": "utensils", "color_hex": "#ea580c"},
    {"name": "ค่าน้ำค่าไฟ", "icon": "zap", "color_hex": "#ca8a04"},
    {"name": "ค่าบ้านและของใช้", "icon": "home", "color_hex": "#4f46e5"},
    {"name": "เดินทางร่วมกัน", "icon": "car", "color_hex": "#2563eb"},
]

DEFAULT_HOUSEHOLD_INCOME_CATEGORIES = [
    {"name": "เงินกองกลาง", "icon": "landmark", "color_hex": "#16a34a"},
    {"name": "รายรับอื่นๆ", "icon": "wallet", "color_hex": "#64748b"},
]


def seed_default_household_data(household: Household, creator) -> None:
    """Seed default wallets and shared categories for a newly created household."""
    from apps.accounts.models import Scope
    from apps.transactions.models import Category, CategoryType, Wallet

    currency = getattr(creator, "default_currency", "THB") or "THB"

    for w_data in DEFAULT_HOUSEHOLD_WALLETS:
        Wallet.objects.get_or_create(
            scope=Scope.HOUSEHOLD,
            household=household,
            name=w_data["name"],
            defaults={
                "owner": None,
                "icon": w_data["icon"],
                "initial_balance": w_data["initial_balance"],
                "currency": currency,
            },
        )

    for c_data in DEFAULT_HOUSEHOLD_EXPENSE_CATEGORIES:
        Category.objects.get_or_create(
            scope=Scope.HOUSEHOLD,
            household=household,
            name=c_data["name"],
            type=CategoryType.EXPENSE,
            defaults={
                "owner": None,
                "icon": c_data["icon"],
                "color_hex": c_data["color_hex"],
                "is_system": True,
            },
        )

    for c_data in DEFAULT_HOUSEHOLD_INCOME_CATEGORIES:
        Category.objects.get_or_create(
            scope=Scope.HOUSEHOLD,
            household=household,
            name=c_data["name"],
            type=CategoryType.INCOME,
            defaults={
                "owner": None,
                "icon": c_data["icon"],
                "color_hex": c_data["color_hex"],
                "is_system": True,
            },
        )

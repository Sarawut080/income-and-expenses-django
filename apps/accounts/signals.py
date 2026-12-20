from decimal import Decimal

from django.db import connection
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Scope, User

DEFAULT_PERSONAL_WALLETS = [
    {"name": "เงินสด", "icon": "banknote", "initial_balance": Decimal("0.00")},
    {"name": "บัญชีธนาคาร", "icon": "landmark", "initial_balance": Decimal("0.00")},
]

DEFAULT_EXPENSE_CATEGORIES = [
    {"name": "อาหาร", "icon": "utensils", "color_hex": "#ea580c"},
    {"name": "กาแฟและเครื่องดื่ม", "icon": "coffee", "color_hex": "#92400e"},
    {"name": "เดินทาง", "icon": "car", "color_hex": "#2563eb"},
    {"name": "ที่พักและค่าเช่า", "icon": "home", "color_hex": "#4f46e5"},
    {"name": "ค่าน้ำค่าไฟ", "icon": "zap", "color_hex": "#ca8a04"},
    {"name": "ช้อปปิ้ง", "icon": "shopping-bag", "color_hex": "#db2777"},
    {"name": "สุขภาพ", "icon": "heart-pulse", "color_hex": "#dc2626"},
]

DEFAULT_INCOME_CATEGORIES = [
    {"name": "เงินเดือน", "icon": "briefcase", "color_hex": "#16a34a"},
    {"name": "รายได้เสริม", "icon": "banknote", "color_hex": "#0d9488"},
    {"name": "อื่นๆ", "icon": "wallet", "color_hex": "#64748b"},
]


@receiver(post_save, sender=User)
def seed_new_user_defaults(
    sender, instance: User, created: bool, raw: bool = False, **kwargs
) -> None:
    """Seed personal wallets, default categories, and starter quick templates on user creation."""
    if raw or not created:
        return

    existing_tables = connection.introspection.table_names()
    required_tables = {
        "transactions_wallet",
        "transactions_category",
        "transactions_quicktemplate",
    }
    if not required_tables.issubset(existing_tables):
        return

    from apps.transactions.models import (
        Category,
        CategoryType,
        QuickTemplate,
        TransactionType,
        Wallet,
    )

    wallets_by_name: dict[str, Wallet] = {}
    for w_data in DEFAULT_PERSONAL_WALLETS:
        wallet, _ = Wallet.objects.get_or_create(
            scope=Scope.PERSONAL,
            owner=instance,
            household=None,
            name=w_data["name"],
            defaults={
                "icon": w_data["icon"],
                "initial_balance": w_data["initial_balance"],
                "currency": instance.default_currency,
            },
        )
        wallets_by_name[w_data["name"]] = wallet

    categories_by_name: dict[str, Category] = {}
    for c_data in DEFAULT_EXPENSE_CATEGORIES:
        category, _ = Category.objects.get_or_create(
            scope=Scope.PERSONAL,
            owner=instance,
            household=None,
            name=c_data["name"],
            type=CategoryType.EXPENSE,
            defaults={
                "icon": c_data["icon"],
                "color_hex": c_data["color_hex"],
                "is_system": True,
            },
        )
        categories_by_name[c_data["name"]] = category

    for c_data in DEFAULT_INCOME_CATEGORIES:
        category, _ = Category.objects.get_or_create(
            scope=Scope.PERSONAL,
            owner=instance,
            household=None,
            name=c_data["name"],
            type=CategoryType.INCOME,
            defaults={
                "icon": c_data["icon"],
                "color_hex": c_data["color_hex"],
                "is_system": True,
            },
        )
        categories_by_name[c_data["name"]] = category

    cash_wallet = wallets_by_name.get("เงินสด")
    coffee_cat = categories_by_name.get("กาแฟและเครื่องดื่ม")
    food_cat = categories_by_name.get("อาหาร")

    if cash_wallet and coffee_cat:
        QuickTemplate.objects.get_or_create(
            user=instance,
            household=None,
            scope=Scope.PERSONAL,
            title="กาแฟ",
            defaults={
                "wallet": cash_wallet,
                "category": coffee_cat,
                "type": TransactionType.EXPENSE,
                "default_amount": Decimal("60.00"),
                "sort_order": 1,
            },
        )

    if cash_wallet and food_cat:
        QuickTemplate.objects.get_or_create(
            user=instance,
            household=None,
            scope=Scope.PERSONAL,
            title="ข้าวเที่ยง",
            defaults={
                "wallet": cash_wallet,
                "category": food_cat,
                "type": TransactionType.EXPENSE,
                "default_amount": Decimal("50.00"),
                "sort_order": 2,
            },
        )

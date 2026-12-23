"""Template context processor exposing active workspace and shared pickers."""

from __future__ import annotations

from django.utils import timezone

from apps.accounts.models import Scope
from apps.households.middleware import make_personal_workspace
from apps.households.models import HouseholdMember
from apps.transactions.icons import (
    LUCIDE_ICON_CHOICES,
    THAI_BANK_LIST,
    WALLET_LUCIDE_ICONS,
)
from apps.transactions.models import Category, CategoryType, QuickTemplate, Wallet


def workspace_context(request) -> dict:
    """Provide workspace state and scoped reference querysets to templates."""
    workspace = getattr(request, "workspace", None) or make_personal_workspace()
    today = timezone.localdate()

    context = {
        "workspace": workspace,
        "today_iso": today.isoformat(),
        "current_month_key": today.strftime("%Y-%m"),
        "lucide_icon_choices": LUCIDE_ICON_CHOICES,
        "thai_bank_choices": THAI_BANK_LIST,
        "wallet_lucide_icons": WALLET_LUCIDE_ICONS,
        "user_households": [],
        "active_wallets": Wallet.objects.none(),
        "active_categories": Category.objects.none(),
        "active_expense_categories": Category.objects.none(),
        "active_income_categories": Category.objects.none(),
        "quick_templates": QuickTemplate.objects.none(),
    }

    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return context

    user_households = list(
        HouseholdMember.objects.select_related("household")
        .filter(user=user)
        .order_by("household__name")
    )

    if workspace.is_household:
        wallets = Wallet.objects.filter(
            scope=Scope.HOUSEHOLD,
            household=workspace.household,
            is_archived=False,
        ).order_by("name")
        categories = Category.objects.filter(
            scope=Scope.HOUSEHOLD,
            household=workspace.household,
        ).order_by("type", "name")
        quick_templates = (
            QuickTemplate.objects.select_related("wallet", "category")
            .filter(scope=Scope.HOUSEHOLD, household=workspace.household)
            .order_by("sort_order", "id")
        )
    else:
        wallets = Wallet.objects.filter(
            scope=Scope.PERSONAL,
            owner=user,
            household__isnull=True,
            is_archived=False,
        ).order_by("name")
        categories = Category.objects.filter(
            scope=Scope.PERSONAL,
            owner=user,
            household__isnull=True,
        ).order_by("type", "name")
        quick_templates = (
            QuickTemplate.objects.select_related("wallet", "category")
            .filter(scope=Scope.PERSONAL, user=user, household__isnull=True)
            .order_by("sort_order", "id")
        )

    context.update(
        {
            "user_households": user_households,
            "active_wallets": wallets,
            "active_categories": categories,
            "active_expense_categories": categories.filter(type=CategoryType.EXPENSE),
            "active_income_categories": categories.filter(type=CategoryType.INCOME),
            "quick_templates": quick_templates,
        }
    )
    return context

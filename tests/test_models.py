"""Model signals, Decimal precision, CheckConstraint, and UniqueConstraint tests."""

from __future__ import annotations

import datetime
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction

from apps.accounts.models import Scope
from apps.households.models import HouseholdMember, HouseholdRole
from apps.transactions.models import (
    Category,
    CategoryType,
    MonthlyBudget,
    NoSpendDay,
    QuickTemplate,
    Transaction,
    TransactionType,
    Wallet,
)

pytestmark = pytest.mark.django_db


def test_user_creation_signal_seeds_defaults(user_a):
    wallet_names = set(
        Wallet.objects.filter(scope=Scope.PERSONAL, owner=user_a).values_list("name", flat=True)
    )
    assert {"เงินสด", "บัญชีธนาคาร"}.issubset(wallet_names)

    expense_cats = Category.objects.filter(
        scope=Scope.PERSONAL, owner=user_a, type=CategoryType.EXPENSE
    ).count()
    income_cats = Category.objects.filter(
        scope=Scope.PERSONAL, owner=user_a, type=CategoryType.INCOME
    ).count()
    assert expense_cats >= 1
    assert income_cats >= 1

    templates = QuickTemplate.objects.filter(scope=Scope.PERSONAL, user=user_a)
    assert templates.count() == 2


def test_decimal_precision_on_monetary_fields(user_a, user_a_wallets, user_a_expense_cat):
    cash, _ = user_a_wallets
    wallet = Wallet.objects.create(
        name="กระเป๋าเก็บออม",
        scope=Scope.PERSONAL,
        owner=user_a,
        initial_balance=Decimal("12345.67"),
    )
    tx = Transaction.objects.create(
        wallet=cash,
        category=user_a_expense_cat,
        created_by=user_a,
        scope=Scope.PERSONAL,
        type=TransactionType.EXPENSE,
        amount=Decimal("99.95"),
        transaction_date=datetime.date.today(),
    )
    budget = MonthlyBudget.objects.create(
        user=user_a,
        scope=Scope.PERSONAL,
        category=user_a_expense_cat,
        month_key="2026-12",
        limit_amount=Decimal("5000.50"),
    )

    wallet.refresh_from_db()
    tx.refresh_from_db()
    budget.refresh_from_db()

    assert isinstance(wallet.initial_balance, Decimal)
    assert wallet.initial_balance == Decimal("12345.67")
    assert isinstance(tx.amount, Decimal)
    assert tx.amount == Decimal("99.95")
    assert isinstance(budget.limit_amount, Decimal)
    assert budget.limit_amount == Decimal("5000.50")


@pytest.mark.parametrize("bad_amount", [Decimal("0.00"), Decimal("-10.00")])
def test_transaction_amount_check_constraint(
    user_a, user_a_wallets, user_a_expense_cat, bad_amount
):
    cash, _ = user_a_wallets
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Transaction.objects.create(
                wallet=cash,
                category=user_a_expense_cat,
                created_by=user_a,
                scope=Scope.PERSONAL,
                type=TransactionType.EXPENSE,
                amount=bad_amount,
                transaction_date=datetime.date.today(),
            )


def test_unique_household_member(household, user_a):
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            HouseholdMember.objects.create(
                household=household,
                user=user_a,
                role=HouseholdRole.MEMBER,
            )


def test_unique_monthly_budget_personal_and_household(user_a, user_a_expense_cat, household):
    MonthlyBudget.objects.create(
        user=user_a,
        scope=Scope.PERSONAL,
        category=user_a_expense_cat,
        month_key="2026-12",
        limit_amount=Decimal("1000.00"),
    )
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            MonthlyBudget.objects.create(
                user=user_a,
                scope=Scope.PERSONAL,
                category=user_a_expense_cat,
                month_key="2026-12",
                limit_amount=Decimal("2000.00"),
            )

    hh_cat = Category.objects.filter(
        scope=Scope.HOUSEHOLD, household=household, type=CategoryType.EXPENSE
    ).first()
    MonthlyBudget.objects.create(
        household=household,
        scope=Scope.HOUSEHOLD,
        category=hh_cat,
        month_key="2026-12",
        limit_amount=Decimal("3000.00"),
    )
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            MonthlyBudget.objects.create(
                household=household,
                scope=Scope.HOUSEHOLD,
                category=hh_cat,
                month_key="2026-12",
                limit_amount=Decimal("4000.00"),
            )


def test_unique_no_spend_day_personal_and_household(user_a, household):
    target = datetime.date(2026, 12, 15)
    NoSpendDay.objects.create(
        user=user_a,
        scope=Scope.PERSONAL,
        date=target,
    )
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            NoSpendDay.objects.create(
                user=user_a,
                scope=Scope.PERSONAL,
                date=target,
            )

    NoSpendDay.objects.create(
        user=user_a,
        household=household,
        scope=Scope.HOUSEHOLD,
        date=target,
    )
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            NoSpendDay.objects.create(
                user=user_a,
                household=household,
                scope=Scope.HOUSEHOLD,
                date=target,
            )

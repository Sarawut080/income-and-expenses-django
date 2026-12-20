"""Shared pytest fixtures for the Personal & Household Expense Tracker."""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.test import Client

from apps.accounts.models import Scope
from apps.households.middleware import SESSION_KEY, WorkspaceContext, make_personal_workspace
from apps.households.models import HouseholdMember, HouseholdRole
from apps.households.services import HouseholdService
from apps.transactions.models import Category, CategoryType, Wallet

User = get_user_model()


@pytest.fixture
def user_a(db):
    return User.objects.create_user(
        username="alice",
        email="alice@example.com",
        password="password123",
    )


@pytest.fixture
def user_b(db):
    return User.objects.create_user(
        username="bob",
        email="bob@example.com",
        password="password123",
    )


@pytest.fixture
def user_c(db):
    return User.objects.create_user(
        username="carol",
        email="carol@example.com",
        password="password123",
    )


@pytest.fixture
def household(db, user_a):
    """Household H with user_a as OWNER and default wallets/categories seeded."""
    return HouseholdService.create_household(user_a, "บ้านสุขสันต์")


@pytest.fixture
def personal_ws_a(user_a):
    return make_personal_workspace()


@pytest.fixture
def household_ws_a(household, user_a):
    membership = HouseholdMember.objects.get(household=household, user=user_a)
    return WorkspaceContext(
        scope=Scope.HOUSEHOLD,
        household=household,
        membership=membership,
        label=household.name,
        session_key=f"household:{household.id}",
    )


@pytest.fixture
def client_a(user_a):
    c = Client()
    c.force_login(user_a)
    return c


@pytest.fixture
def client_b(user_b):
    c = Client()
    c.force_login(user_b)
    return c


@pytest.fixture
def client_a_household(user_a, household):
    c = Client()
    c.force_login(user_a)
    session = c.session
    session[SESSION_KEY] = f"household:{household.id}"
    session.save()
    return c


@pytest.fixture
def user_a_wallets(user_a):
    cash = Wallet.objects.get(scope=Scope.PERSONAL, owner=user_a, name="เงินสด")
    bank = Wallet.objects.get(scope=Scope.PERSONAL, owner=user_a, name="บัญชีธนาคาร")
    return cash, bank


@pytest.fixture
def user_a_expense_cat(user_a):
    return Category.objects.filter(
        scope=Scope.PERSONAL, owner=user_a, type=CategoryType.EXPENSE
    ).first()


@pytest.fixture
def user_a_income_cat(user_a):
    return Category.objects.filter(
        scope=Scope.PERSONAL, owner=user_a, type=CategoryType.INCOME
    ).first()


@pytest.fixture
def hh_member_c(db, household, user_c):
    """Add user_c to household as a non-OWNER MEMBER."""
    return HouseholdMember.objects.create(
        household=household,
        user=user_c,
        role=HouseholdRole.MEMBER,
    )

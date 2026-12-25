"""URL routes for transactions app."""

from django.urls import path

from apps.transactions import views

app_name = "transactions"

urlpatterns = [
    path("", views.transaction_list, name="list"),
    path("create/", views.transaction_create, name="create"),
    path("<int:pk>/edit/", views.transaction_update, name="update"),
    path("<int:pk>/delete/", views.transaction_delete, name="delete"),
    path("quick/<int:template_id>/", views.quick_add, name="quick_add"),
    path("quick/create/", views.quick_create, name="quick_create"),
    path("quick/<int:pk>/delete/", views.quick_delete, name="quick_delete"),
    path("wallets-budgets/", views.wallets_budgets, name="wallets_budgets"),
    path("wallets/create/", views.wallet_create, name="wallet_create"),
    path("wallets/<int:pk>/edit/", views.wallet_update, name="wallet_update"),
    path("wallets/<int:pk>/reconcile/", views.wallet_reconcile, name="wallet_reconcile"),
    path("wallets/<int:pk>/archive/", views.wallet_archive, name="wallet_archive"),
    path("wallets/<int:pk>/delete/", views.wallet_delete, name="wallet_delete"),
    path("categories/create/", views.category_create, name="category_create"),
    path("categories/<int:pk>/delete/", views.category_delete, name="category_delete"),
    path("budgets/save/", views.budget_upsert, name="budget_upsert"),
    path("budgets/<int:pk>/delete/", views.budget_delete, name="budget_delete"),
    path("recurring/", views.recurring_list, name="recurring"),
    path("recurring/create/", views.recurring_create, name="recurring_create"),
    path("recurring/<int:pk>/toggle/", views.recurring_toggle, name="recurring_toggle"),
    path("recurring/<int:pk>/delete/", views.recurring_delete, name="recurring_delete"),
    path("no-spend/toggle/", views.no_spend_toggle, name="no_spend_toggle"),
    path("api/ingest/notification/", views.api_ingest_notification, name="api_ingest_notification"),
    path("api/ingest/slip/", views.api_ingest_slip, name="api_ingest_slip"),
    path("auto-ingest/", views.auto_ingest_page, name="auto_ingest"),
    path("auto-ingest/settings/", views.auto_ingest_settings, name="auto_ingest_settings"),
    path(
        "auto-ingest/rotate-token/",
        views.auto_ingest_rotate_token,
        name="auto_ingest_rotate_token",
    ),
    path("auto-ingest/test/", views.auto_ingest_test, name="auto_ingest_test"),
    path("auto-ingest/<int:pk>/approve/", views.auto_ingest_approve, name="auto_ingest_approve"),
    path("auto-ingest/<int:pk>/dismiss/", views.auto_ingest_dismiss, name="auto_ingest_dismiss"),
]

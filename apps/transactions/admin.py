from django.contrib import admin

from .models import (
    Category,
    IngestLog,
    MonthlyBudget,
    NoSpendDay,
    QuickTemplate,
    RecurringRule,
    Transaction,
    Wallet,
    WebhookToken,
)


@admin.register(Wallet)
class WalletAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "scope",
        "owner",
        "household",
        "initial_balance",
        "currency",
        "is_archived",
    )
    list_filter = ("scope", "currency", "is_archived")
    search_fields = ("name",)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "type", "scope", "icon", "color_hex", "is_system", "owner", "household")
    list_filter = ("type", "scope", "is_system")
    search_fields = ("name",)


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = (
        "transaction_date",
        "type",
        "amount",
        "wallet",
        "destination_wallet",
        "category",
        "scope",
        "created_by",
        "household",
        "is_auto_generated",
    )
    list_filter = ("type", "scope", "is_auto_generated", "transaction_date")
    search_fields = ("note",)
    date_hierarchy = "transaction_date"


@admin.register(QuickTemplate)
class QuickTemplateAdmin(admin.ModelAdmin):
    list_display = ("title", "type", "default_amount", "scope", "wallet", "category", "sort_order")
    list_filter = ("type", "scope")
    search_fields = ("title",)


@admin.register(RecurringRule)
class RecurringRuleAdmin(admin.ModelAdmin):
    list_display = ("title", "type", "amount", "frequency", "next_run_date", "scope", "is_active")
    list_filter = ("type", "frequency", "scope", "is_active")
    search_fields = ("title",)


@admin.register(MonthlyBudget)
class MonthlyBudgetAdmin(admin.ModelAdmin):
    list_display = ("month_key", "category", "limit_amount", "scope", "user", "household")
    list_filter = ("scope", "month_key")
    search_fields = ("category__name", "month_key")


@admin.register(NoSpendDay)
class NoSpendDayAdmin(admin.ModelAdmin):
    list_display = ("date", "scope", "user", "household", "created_at")
    list_filter = ("scope", "date")


@admin.register(WebhookToken)
class WebhookTokenAdmin(admin.ModelAdmin):
    list_display = ("user", "is_active", "auto_save", "default_wallet", "last_used_at")
    list_filter = ("is_active", "auto_save")


@admin.register(IngestLog)
class IngestLogAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "user",
        "source",
        "status",
        "parsed_bank_code",
        "parsed_type",
        "parsed_amount",
        "transaction",
    )
    list_filter = ("status", "source", "parsed_bank_code")
    search_fields = ("raw_title", "raw_text", "parsed_ref")

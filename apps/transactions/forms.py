"""Forms for transactions, wallets, categories, budgets, quick templates, and recurring rules."""

from decimal import Decimal

from django import forms
from django.utils import timezone

from apps.transactions.icons import (
    VALID_LUCIDE_ICON_NAMES,
    VALID_WALLET_ICON_VALUES,
)
from apps.transactions.models import (
    CategoryType,
    Frequency,
    TransactionType,
)


class TransactionForm(forms.Form):
    type = forms.ChoiceField(choices=TransactionType.choices, label="ประเภท")
    amount = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
        label="จำนวนเงิน",
    )
    wallet = forms.IntegerField(label="กระเป๋าต้นทาง")
    destination_wallet = forms.IntegerField(required=False, label="กระเป๋าปลายทาง")
    category = forms.IntegerField(required=False, label="หมวดหมู่")
    transaction_date = forms.DateField(label="วันที่", initial=timezone.localdate)
    note = forms.CharField(required=False, label="หมายเหตุ")


class WalletForm(forms.Form):
    name = forms.CharField(max_length=100, label="ชื่อกระเป๋า")
    initial_balance = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        initial=Decimal("0.00"),
        required=False,
        label="ยอดเงินในบัญชีจริง (บาท)",
    )
    currency = forms.CharField(max_length=3, initial="THB", required=False, label="สกุลเงิน")
    icon = forms.CharField(max_length=40, initial="wallet", required=False, label="ไอคอน")

    def clean_initial_balance(self):
        return self.cleaned_data.get("initial_balance") or Decimal("0.00")

    def clean_currency(self):
        return (self.cleaned_data.get("currency") or "THB").strip().upper()[:3]

    def clean_icon(self):
        val = (self.cleaned_data.get("icon") or "wallet").strip()[:40]
        if val in VALID_WALLET_ICON_VALUES:
            return val
        return "wallet"


class WalletUpdateForm(forms.Form):
    name = forms.CharField(max_length=100, label="ชื่อกระเป๋า")
    currency = forms.CharField(max_length=3, initial="THB", required=False, label="สกุลเงิน")
    icon = forms.CharField(max_length=40, initial="wallet", required=False, label="ไอคอน")

    def clean_currency(self):
        return (self.cleaned_data.get("currency") or "THB").strip().upper()[:3]

    def clean_icon(self):
        val = (self.cleaned_data.get("icon") or "wallet").strip()[:40]
        if val in VALID_WALLET_ICON_VALUES:
            return val
        return "wallet"


class WalletReconcileForm(forms.Form):
    actual_balance = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        label="ยอดเงินจริงในบัญชีตอนนี้ (บาท)",
    )
    note = forms.CharField(max_length=200, required=False, label="หมายเหตุ")


class CategoryForm(forms.Form):
    name = forms.CharField(max_length=100, label="ชื่อหมวดหมู่")
    type = forms.ChoiceField(choices=CategoryType.choices, label="ประเภท")
    icon = forms.CharField(max_length=40, initial="wallet", required=False, label="ไอคอน")
    color_hex = forms.CharField(max_length=7, initial="#64748b", required=False, label="สี")

    def clean_icon(self):
        val = (self.cleaned_data.get("icon") or "wallet").strip()[:40]
        if val in VALID_LUCIDE_ICON_NAMES:
            return val
        return "wallet"

    def clean_color_hex(self):
        val = (self.cleaned_data.get("color_hex") or "#64748b").strip()
        if not val.startswith("#") or len(val) != 7:
            return "#64748b"
        return val


class BudgetForm(forms.Form):
    category = forms.IntegerField(label="หมวดหมู่")
    month_key = forms.RegexField(regex=r"^\d{4}-\d{2}$", label="เดือน")
    limit_amount = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
        label="งบประมาณ",
    )


class QuickTemplateForm(forms.Form):
    title = forms.CharField(max_length=80, label="ชื่อรายการด่วน")
    type = forms.ChoiceField(choices=CategoryType.choices, label="ประเภท")
    default_amount = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
        label="จำนวนเงินเริ่มต้น",
    )
    wallet = forms.IntegerField(label="กระเป๋าเงิน")
    category = forms.IntegerField(label="หมวดหมู่")


class RecurringRuleForm(forms.Form):
    title = forms.CharField(max_length=120, label="ชื่อรายการประจำ")
    type = forms.ChoiceField(choices=CategoryType.choices, label="ประเภท")
    amount = forms.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
        label="จำนวนเงิน",
    )
    wallet = forms.IntegerField(label="กระเป๋าเงิน")
    category = forms.IntegerField(label="หมวดหมู่")
    frequency = forms.ChoiceField(choices=Frequency.choices, label="ความถี่")
    day_of_month = forms.IntegerField(
        required=False,
        min_value=1,
        max_value=31,
        label="วันที่ของเดือน",
    )
    next_run_date = forms.DateField(label="รอบถัดไป", initial=timezone.localdate)

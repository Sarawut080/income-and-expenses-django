"""Views for transactions, quick templates, wallets, budgets, recurring, and no-spend days."""

from __future__ import annotations

import datetime
import json
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import ProtectedError, Q, Sum
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.accounts.models import Scope
from apps.analytics.services import get_wallet_balances, parse_month_key
from apps.households.models import HouseholdMember
from apps.transactions.forms import (
    BudgetForm,
    CategoryForm,
    QuickTemplateForm,
    RecurringRuleForm,
    TransactionForm,
    WalletForm,
    WalletReconcileForm,
    WalletUpdateForm,
)
from apps.transactions.ingest_service import IngestService
from apps.transactions.models import (
    Category,
    CategoryType,
    IngestLog,
    IngestStatus,
    MonthlyBudget,
    QuickTemplate,
    RecurringRule,
    Transaction,
    TransactionType,
    Wallet,
)
from apps.transactions.services import (
    TransactionService,
    _get_scoped_category,
    _get_scoped_wallet,
)


def _htmx_trigger(payload: dict, status: int = 200) -> HttpResponse:
    response = HttpResponse("", status=status)
    # Keep header ASCII-escaped JSON so Django does not RFC-2047 base64-encode Thai text.
    response["HX-Trigger"] = json.dumps(payload)
    return response


def _scoped_tx_qs(workspace, user):
    if workspace.is_household:
        return Transaction.objects.filter(
            scope=Scope.HOUSEHOLD,
            household=workspace.household,
        )
    return Transaction.objects.filter(
        scope=Scope.PERSONAL,
        created_by=user,
        household__isnull=True,
    )


def _redirect_back(request, fallback_name: str = "analytics:dashboard"):
    referer = request.POST.get("next") or request.META.get("HTTP_REFERER")
    if referer:
        return redirect(referer)
    return redirect(reverse(fallback_name))


@login_required
@require_GET
def transaction_list(request):
    qs = (
        _scoped_tx_qs(request.workspace, request.user)
        .select_related("wallet", "destination_wallet", "category", "created_by")
        .order_by("-transaction_date", "-created_at")
    )

    q = (request.GET.get("q") or "").strip()
    tx_type = (request.GET.get("type") or "").strip().upper()
    category_id = (request.GET.get("category") or "").strip()
    wallet_id = (request.GET.get("wallet") or "").strip()
    member_id = (request.GET.get("member") or "").strip()
    date_from = (request.GET.get("date_from") or "").strip()
    date_to = (request.GET.get("date_to") or "").strip()

    if q:
        qs = qs.filter(
            Q(note__icontains=q)
            | Q(category__name__icontains=q)
            | Q(wallet__name__icontains=q)
        )
    if tx_type in TransactionType.values:
        qs = qs.filter(type=tx_type)
    if category_id.isdigit():
        qs = qs.filter(category_id=int(category_id))
    if wallet_id.isdigit():
        wid = int(wallet_id)
        qs = qs.filter(Q(wallet_id=wid) | Q(destination_wallet_id=wid))
    if member_id.isdigit() and request.workspace.is_household:
        qs = qs.filter(created_by_id=int(member_id))
    if date_from:
        try:
            qs = qs.filter(transaction_date__gte=datetime.date.fromisoformat(date_from))
        except ValueError:
            pass
    if date_to:
        try:
            qs = qs.filter(transaction_date__lte=datetime.date.fromisoformat(date_to))
        except ValueError:
            pass

    totals = qs.aggregate(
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
    )

    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    members = []
    if request.workspace.is_household:
        members = list(
            HouseholdMember.objects.select_related("user")
            .filter(household=request.workspace.household)
            .order_by("user__username")
        )

    context = {
        "page_obj": page_obj,
        "transactions": page_obj.object_list,
        "total_income": totals["income"],
        "total_expense": totals["expense"],
        "total_net": totals["income"] - totals["expense"],
        "members": members,
        "filters": {
            "q": q,
            "type": tx_type,
            "category": category_id,
            "wallet": wallet_id,
            "member": member_id,
            "date_from": date_from,
            "date_to": date_to,
        },
    }

    template_name = (
        "transactions/_tx_table.html"
        if request.htmx and request.htmx.target == "tx-table-container"
        else "transactions/list.html"
    )
    return render(request, template_name, context)


@login_required
@require_POST
def transaction_create(request):
    form = TransactionForm(request.POST)
    if not form.is_valid():
        msg = "ข้อมูลไม่ครบถ้วน"
        if request.htmx:
            return _htmx_trigger(
                {"showToast": {"message": msg, "level": "error"}},
                status=400,
            )
        messages.error(request, msg)
        return _redirect_back(request)

    cd = form.cleaned_data
    try:
        tx, alert = TransactionService.create_transaction(
            request.workspace,
            request.user,
            tx_type=cd["type"],
            amount=cd["amount"],
            wallet=cd["wallet"],
            destination_wallet=cd.get("destination_wallet"),
            category=cd.get("category"),
            transaction_date=cd["transaction_date"],
            note=cd.get("note", ""),
        )
    except PermissionDenied:
        if request.htmx:
            return _htmx_trigger(
                {"showToast": {"message": "ไม่มีสิทธิ์เข้าถึง", "level": "error"}},
                status=403,
            )
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")
    except ValidationError as exc:
        if request.htmx:
            return _htmx_trigger(
                {"showToast": {"message": exc.message, "level": "error"}},
                status=400,
            )
        messages.error(request, exc.message)
        return _redirect_back(request)

    if tx.type == TransactionType.INCOME:
        sign = "+"
    elif tx.type == TransactionType.EXPENSE:
        sign = "-"
    else:
        sign = ""
    saved_msg = f"บันทึกแล้ว · {sign}{tx.amount:,.2f} ฿"
    toast_msg = alert.message if alert else saved_msg
    toast_level = alert.level if alert else "success"

    if request.htmx:
        return _htmx_trigger(
            {
                "txUpdated": True,
                "closeNumpad": True,
                "showToast": {"message": toast_msg, "level": toast_level},
            }
        )

    if alert:
        messages.warning(request, alert.message)
    else:
        messages.success(request, saved_msg)
    return _redirect_back(request)


@login_required
@require_http_methods(["GET", "POST"])
def transaction_update(request, pk: int):
    tx = get_object_or_404(Transaction, pk=pk)
    try:
        TransactionService.verify_access(request.workspace, request.user, tx)
    except PermissionDenied:
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")

    if request.method == "POST":
        form = TransactionForm(request.POST)
        if not form.is_valid():
            messages.error(request, "ข้อมูลไม่ครบถ้วน")
            return render(request, "transactions/form.html", {"form": form, "tx": tx})

        cd = form.cleaned_data
        try:
            _, alert = TransactionService.update_transaction(
                request.workspace,
                request.user,
                tx,
                tx_type=cd["type"],
                amount=cd["amount"],
                wallet=cd["wallet"],
                destination_wallet=cd.get("destination_wallet"),
                category=cd.get("category"),
                transaction_date=cd["transaction_date"],
                note=cd.get("note", ""),
            )
        except PermissionDenied:
            return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")
        except ValidationError as exc:
            messages.error(request, exc.message)
            return render(request, "transactions/form.html", {"form": form, "tx": tx})

        if alert:
            messages.warning(request, alert.message)
        else:
            messages.success(request, "บันทึกแล้ว")
        return redirect("transactions:list")

    initial = {
        "type": tx.type,
        "amount": tx.amount,
        "wallet": tx.wallet_id,
        "destination_wallet": tx.destination_wallet_id,
        "category": tx.category_id,
        "transaction_date": tx.transaction_date,
        "note": tx.note,
    }
    return render(
        request,
        "transactions/form.html",
        {"form": TransactionForm(initial=initial), "tx": tx},
    )


@login_required
@require_POST
def transaction_delete(request, pk: int):
    try:
        TransactionService.delete_transaction(request.workspace, request.user, pk)
    except PermissionDenied:
        if request.htmx:
            return _htmx_trigger(
                {"showToast": {"message": "ไม่มีสิทธิ์เข้าถึง", "level": "error"}},
                status=403,
            )
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")
    except ValidationError as exc:
        if request.htmx:
            return _htmx_trigger(
                {"showToast": {"message": exc.message, "level": "error"}},
                status=404,
            )
        messages.error(request, exc.message)
        return _redirect_back(request, "transactions:list")

    if request.htmx:
        return _htmx_trigger(
            {
                "txUpdated": True,
                "showToast": {"message": "ลบแล้ว", "level": "success"},
            }
        )
    messages.success(request, "ลบแล้ว")
    return _redirect_back(request, "transactions:list")


@login_required
@require_POST
def quick_add(request, template_id: int):
    try:
        tx, alert = TransactionService.execute_quick_template(
            request.workspace,
            request.user,
            template_id,
        )
    except PermissionDenied:
        if request.htmx:
            return _htmx_trigger(
                {"showToast": {"message": "ไม่มีสิทธิ์เข้าถึง", "level": "error"}},
                status=403,
            )
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")
    except ValidationError as exc:
        if request.htmx:
            return _htmx_trigger(
                {"showToast": {"message": exc.message, "level": "error"}},
                status=400,
            )
        messages.error(request, exc.message)
        return _redirect_back(request)

    sign = "+" if tx.type == TransactionType.INCOME else "-"
    saved_msg = f"บันทึกแล้ว · {tx.note} {sign}{tx.amount:,.2f} ฿"
    toast_msg = alert.message if alert else saved_msg
    toast_level = alert.level if alert else "success"
    if request.htmx:
        return _htmx_trigger(
            {
                "txUpdated": True,
                "showToast": {"message": toast_msg, "level": toast_level},
            }
        )
    if alert:
        messages.warning(request, alert.message)
    else:
        messages.success(request, saved_msg)
    return _redirect_back(request)


@login_required
@require_POST
def quick_create(request):
    form = QuickTemplateForm(request.POST)
    if not form.is_valid():
        messages.error(request, "ข้อมูลไม่ครบถ้วน")
        return redirect("transactions:wallets_budgets")

    cd = form.cleaned_data
    try:
        wallet = _get_scoped_wallet(request.workspace, request.user, cd["wallet"])
        category = _get_scoped_category(request.workspace, request.user, cd["category"])
    except PermissionDenied:
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")

    QuickTemplate.objects.create(
        user=request.user,
        household=request.workspace.household if request.workspace.is_household else None,
        scope=Scope.HOUSEHOLD if request.workspace.is_household else Scope.PERSONAL,
        wallet=wallet,
        category=category,
        title=cd["title"].strip(),
        type=cd["type"],
        default_amount=cd["default_amount"],
    )
    messages.success(request, "บันทึกแล้ว")
    return redirect("transactions:wallets_budgets")


@login_required
@require_POST
def quick_delete(request, pk: int):
    qs = QuickTemplate.objects.filter(id=pk)
    if request.workspace.is_household:
        tpl = qs.filter(scope=Scope.HOUSEHOLD, household=request.workspace.household).first()
    else:
        tpl = qs.filter(scope=Scope.PERSONAL, user=request.user, household__isnull=True).first()
    if not tpl:
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")
    tpl.delete()
    messages.success(request, "ลบแล้ว")
    return redirect("transactions:wallets_budgets")


@login_required
@require_GET
def wallets_budgets(request):
    _, _, month_key = parse_month_key(request.GET.get("month"))
    wallet_balances = get_wallet_balances(request.workspace, request.user, include_archived=True)

    if request.workspace.is_household:
        budgets = list(
            MonthlyBudget.objects.select_related("category")
            .filter(
                scope=Scope.HOUSEHOLD,
                household=request.workspace.household,
                month_key=month_key,
            )
            .order_by("category__name")
        )
        categories = list(
            Category.objects.filter(
                scope=Scope.HOUSEHOLD,
                household=request.workspace.household,
            ).order_by("type", "name")
        )
    else:
        budgets = list(
            MonthlyBudget.objects.select_related("category")
            .filter(
                scope=Scope.PERSONAL,
                user=request.user,
                household__isnull=True,
                month_key=month_key,
            )
            .order_by("category__name")
        )
        categories = list(
            Category.objects.filter(
                scope=Scope.PERSONAL,
                owner=request.user,
                household__isnull=True,
            ).order_by("type", "name")
        )

    active_wallet_balances = [w for w in wallet_balances if not w["wallet"].is_archived]
    archived_wallet_balances = [w for w in wallet_balances if w["wallet"].is_archived]

    return render(
        request,
        "transactions/wallets_budgets.html",
        {
            "wallet_balances": wallet_balances,
            "active_wallet_balances": active_wallet_balances,
            "archived_wallet_balances": archived_wallet_balances,
            "budgets": budgets,
            "expense_categories": [c for c in categories if c.type == CategoryType.EXPENSE],
            "income_categories": [c for c in categories if c.type == CategoryType.INCOME],
            "selected_month_key": month_key,
        },
    )


@login_required
@require_POST
def wallet_create(request):
    form = WalletForm(request.POST)
    if not form.is_valid():
        messages.error(request, "ข้อมูลกระเป๋าไม่ถูกต้อง")
        return redirect("transactions:wallets_budgets")

    cd = form.cleaned_data
    Wallet.objects.create(
        name=cd["name"].strip(),
        scope=Scope.HOUSEHOLD if request.workspace.is_household else Scope.PERSONAL,
        owner=None if request.workspace.is_household else request.user,
        household=request.workspace.household if request.workspace.is_household else None,
        initial_balance=cd["initial_balance"],
        currency=cd["currency"],
        icon=cd["icon"],
    )
    messages.success(request, "บันทึกแล้ว")
    return redirect("transactions:wallets_budgets")


@login_required
@require_POST
def wallet_update(request, pk: int):
    try:
        wallet = _get_scoped_wallet(request.workspace, request.user, pk)
    except PermissionDenied:
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")

    form = WalletUpdateForm(request.POST)
    if not form.is_valid():
        messages.error(request, "ข้อมูลกระเป๋าไม่ถูกต้อง")
        return redirect("transactions:wallets_budgets")

    cd = form.cleaned_data
    wallet.name = cd["name"].strip()
    wallet.currency = cd["currency"]
    wallet.icon = cd["icon"]
    wallet.save(update_fields=["name", "currency", "icon"])
    messages.success(request, "บันทึกแล้ว")
    return redirect("transactions:wallets_budgets")


@login_required
@require_POST
def wallet_reconcile(request, pk: int):
    form = WalletReconcileForm(request.POST)
    if not form.is_valid():
        messages.error(request, "จำนวนเงินไม่ถูกต้อง")
        return redirect("transactions:wallets_budgets")

    cd = form.cleaned_data
    try:
        tx, diff = TransactionService.reconcile_wallet_balance(
            request.workspace,
            request.user,
            pk,
            actual_balance=cd["actual_balance"],
            note=cd.get("note", ""),
        )
    except PermissionDenied:
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")
    except ValidationError as exc:
        messages.error(request, exc.message)
        return redirect("transactions:wallets_budgets")

    if tx is None:
        messages.success(request, "ยอดตรงกับบัญชีจริงแล้ว")
    else:
        sign = "+" if diff > 0 else "-"
        messages.success(request, f"ปรับยอดแล้ว · {sign}{abs(diff):,.2f} ฿")
    return redirect("transactions:wallets_budgets")


@login_required
@require_POST
def wallet_delete(request, pk: int):
    try:
        result = TransactionService.delete_wallet(request.workspace, request.user, pk)
    except PermissionDenied:
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")

    name = result["wallet_name"]
    deleted_tx = result["deleted_tx"]
    if deleted_tx > 0:
        messages.success(request, f"ลบกระเป๋า {name} และรายการ {deleted_tx} รายการแล้ว")
    else:
        messages.success(request, f"ลบกระเป๋า {name} แล้ว")
    return redirect("transactions:wallets_budgets")


@login_required
@require_POST
def wallet_archive(request, pk: int):
    try:
        wallet = _get_scoped_wallet(request.workspace, request.user, pk)
    except PermissionDenied:
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")

    wallet.is_archived = not wallet.is_archived
    wallet.save(update_fields=["is_archived"])
    messages.success(request, "เก็บเข้าคลังแล้ว" if wallet.is_archived else "กู้คืนกระเป๋าแล้ว")
    return redirect("transactions:wallets_budgets")


@login_required
@require_POST
def category_create(request):
    form = CategoryForm(request.POST)
    if not form.is_valid():
        messages.error(request, "ข้อมูลหมวดหมู่ไม่ถูกต้อง")
        return redirect("transactions:wallets_budgets")

    cd = form.cleaned_data
    Category.objects.create(
        name=cd["name"].strip(),
        type=cd["type"],
        icon=cd["icon"],
        color_hex=cd["color_hex"],
        is_system=False,
        scope=Scope.HOUSEHOLD if request.workspace.is_household else Scope.PERSONAL,
        owner=None if request.workspace.is_household else request.user,
        household=request.workspace.household if request.workspace.is_household else None,
    )
    messages.success(request, "บันทึกแล้ว")
    return redirect("transactions:wallets_budgets")


@login_required
@require_POST
def category_delete(request, pk: int):
    try:
        category = _get_scoped_category(request.workspace, request.user, pk)
    except PermissionDenied:
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")

    try:
        category.delete()
    except ProtectedError:
        messages.error(request, "หมวดหมู่นี้ถูกใช้งานอยู่")
        return redirect("transactions:wallets_budgets")

    messages.success(request, "ลบแล้ว")
    return redirect("transactions:wallets_budgets")


@login_required
@require_POST
def budget_upsert(request):
    form = BudgetForm(request.POST)
    if not form.is_valid():
        messages.error(request, "ข้อมูลงบประมาณไม่ถูกต้อง")
        return redirect("transactions:wallets_budgets")

    cd = form.cleaned_data
    try:
        category = _get_scoped_category(request.workspace, request.user, cd["category"])
    except PermissionDenied:
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")

    if request.workspace.is_household:
        MonthlyBudget.objects.update_or_create(
            scope=Scope.HOUSEHOLD,
            household=request.workspace.household,
            category=category,
            month_key=cd["month_key"],
            defaults={"user": None, "limit_amount": cd["limit_amount"]},
        )
    else:
        MonthlyBudget.objects.update_or_create(
            scope=Scope.PERSONAL,
            user=request.user,
            household=None,
            category=category,
            month_key=cd["month_key"],
            defaults={"limit_amount": cd["limit_amount"]},
        )

    messages.success(request, "บันทึกแล้ว")
    return redirect(f"{reverse('transactions:wallets_budgets')}?month={cd['month_key']}")


@login_required
@require_POST
def budget_delete(request, pk: int):
    qs = MonthlyBudget.objects.filter(id=pk)
    if request.workspace.is_household:
        budget = qs.filter(scope=Scope.HOUSEHOLD, household=request.workspace.household).first()
    else:
        budget = qs.filter(scope=Scope.PERSONAL, user=request.user, household__isnull=True).first()
    if not budget:
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")
    budget.delete()
    messages.success(request, "ลบแล้ว")
    return redirect("transactions:wallets_budgets")


@login_required
@require_GET
def recurring_list(request):
    if request.workspace.is_household:
        rules = list(
            RecurringRule.objects.select_related("wallet", "category")
            .filter(scope=Scope.HOUSEHOLD, household=request.workspace.household)
            .order_by("next_run_date", "title")
        )
    else:
        rules = list(
            RecurringRule.objects.select_related("wallet", "category")
            .filter(scope=Scope.PERSONAL, user=request.user, household__isnull=True)
            .order_by("next_run_date", "title")
        )
    return render(
        request,
        "transactions/recurring.html",
        {"rules": rules, "form": RecurringRuleForm()},
    )


@login_required
@require_POST
def recurring_create(request):
    form = RecurringRuleForm(request.POST)
    if not form.is_valid():
        messages.error(request, "ข้อมูลรายการประจำไม่ถูกต้อง")
        return redirect("transactions:recurring")

    cd = form.cleaned_data
    try:
        wallet = _get_scoped_wallet(request.workspace, request.user, cd["wallet"])
        category = _get_scoped_category(request.workspace, request.user, cd["category"])
    except PermissionDenied:
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")

    RecurringRule.objects.create(
        user=request.user,
        household=request.workspace.household if request.workspace.is_household else None,
        scope=Scope.HOUSEHOLD if request.workspace.is_household else Scope.PERSONAL,
        wallet=wallet,
        category=category,
        title=cd["title"].strip(),
        type=cd["type"],
        amount=cd["amount"],
        frequency=cd["frequency"],
        day_of_month=cd.get("day_of_month"),
        next_run_date=cd["next_run_date"],
        is_active=True,
    )
    messages.success(request, "บันทึกแล้ว")
    return redirect("transactions:recurring")


@login_required
@require_POST
def recurring_toggle(request, pk: int):
    qs = RecurringRule.objects.filter(id=pk)
    if request.workspace.is_household:
        rule = qs.filter(scope=Scope.HOUSEHOLD, household=request.workspace.household).first()
    else:
        rule = qs.filter(scope=Scope.PERSONAL, user=request.user, household__isnull=True).first()
    if not rule:
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")

    rule.is_active = not rule.is_active
    rule.save(update_fields=["is_active"])
    messages.success(request, "เปิดใช้งานแล้ว" if rule.is_active else "ปิดใช้งานแล้ว")
    return redirect("transactions:recurring")


@login_required
@require_POST
def recurring_delete(request, pk: int):
    qs = RecurringRule.objects.filter(id=pk)
    if request.workspace.is_household:
        rule = qs.filter(scope=Scope.HOUSEHOLD, household=request.workspace.household).first()
    else:
        rule = qs.filter(scope=Scope.PERSONAL, user=request.user, household__isnull=True).first()
    if not rule:
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")

    rule.delete()
    messages.success(request, "ลบแล้ว")
    return redirect("transactions:recurring")


@login_required
@require_POST
def no_spend_toggle(request):
    date_str = (request.POST.get("date") or "").strip()
    if date_str:
        try:
            target_date = datetime.date.fromisoformat(date_str)
        except ValueError:
            if request.htmx:
                return _htmx_trigger(
                    {"showToast": {"message": "รูปแบบวันที่ไม่ถูกต้อง", "level": "error"}},
                    status=400,
                )
            messages.error(request, "รูปแบบวันที่ไม่ถูกต้อง")
            return _redirect_back(request)
    else:
        target_date = timezone.localdate()

    try:
        _, msg = TransactionService.toggle_no_spend_day(
            request.workspace,
            request.user,
            target_date,
        )
    except ValidationError as exc:
        if request.htmx:
            return _htmx_trigger(
                {"showToast": {"message": exc.message, "level": "error"}},
                status=400,
            )
        messages.error(request, exc.message)
        return _redirect_back(request)

    if request.htmx:
        return _htmx_trigger(
            {
                "txUpdated": True,
                "showToast": {"message": msg, "level": "success"},
            }
        )
    messages.success(request, msg)
    return _redirect_back(request)


def _extract_ingest_payload(request) -> dict[str, str]:
    """Read notification or slip fields from either JSON body or form/multipart POST."""
    content_type = (request.content_type or "").lower()
    if "application/json" in content_type:
        try:
            body = json.loads(request.body.decode("utf-8") or "{}")
            if not isinstance(body, dict):
                body = {}
        except (ValueError, UnicodeDecodeError):
            body = {}
        return {
            "text": str(body.get("text") or body.get("message") or body.get("body") or ""),
            "title": str(body.get("title") or body.get("sender") or ""),
            "source": str(body.get("source") or "webhook"),
            "qr_payload": str(body.get("qr_payload") or body.get("qr") or ""),
        }
    return {
        "text": request.POST.get("text")
        or request.POST.get("message")
        or request.POST.get("body")
        or "",
        "title": request.POST.get("title") or request.POST.get("sender") or "",
        "source": request.POST.get("source") or "webhook",
        "qr_payload": request.POST.get("qr_payload") or request.POST.get("qr") or "",
    }


def _handle_ingest_api(request, *, is_slip: bool) -> JsonResponse:
    auth_header = request.META.get("HTTP_AUTHORIZATION", "")
    token_obj = IngestService.authenticate_bearer(auth_header)
    if not token_obj:
        return JsonResponse(
            {"ok": False, "error": "โทเคนไม่ถูกต้องหรือถูกปิดใช้งาน"},
            status=401,
        )

    payload = _extract_ingest_payload(request)
    if not payload["text"].strip() and not payload["title"].strip():
        return JsonResponse(
            {"ok": False, "error": "กรุณาส่งฟิลด์ text หรือ message"},
            status=400,
        )

    default_source = "ios_slip" if is_slip else "ios_sms"
    result = IngestService.ingest(
        token_obj,
        raw_text=payload["text"],
        raw_title=payload["title"],
        source=payload["source"] or default_source,
        qr_payload=payload["qr_payload"],
        is_slip=is_slip,
    )
    ok_statuses = {IngestStatus.SAVED, IngestStatus.PENDING, IngestStatus.DUPLICATE}
    return JsonResponse(
        {
            "ok": result.status in ok_statuses,
            "status": result.status,
            "message": result.message,
            "transaction_id": result.transaction.id if result.transaction else None,
            "log_id": result.log.id if result.log else None,
            "amount": str(result.parsed.amount) if result.parsed else None,
            "type": result.parsed.tx_type if result.parsed else None,
            "bank_code": result.parsed.bank_code if result.parsed else "",
            "wallet": result.matched_wallet.name if result.matched_wallet else None,
            "category": result.matched_category.name if result.matched_category else None,
        },
        status=200,
    )


@csrf_exempt
@require_POST
def api_ingest_notification(request):
    return _handle_ingest_api(request, is_slip=False)


@csrf_exempt
@require_POST
def api_ingest_slip(request):
    return _handle_ingest_api(request, is_slip=True)


@login_required
@require_GET
def auto_ingest_page(request):
    token_obj = IngestService.get_or_create_token(request.user)
    personal_wallets = list(
        Wallet.objects.filter(
            scope=Scope.PERSONAL,
            owner=request.user,
            household__isnull=True,
            is_archived=False,
        ).order_by("name")
    )
    personal_expense_cats = list(
        Category.objects.filter(
            scope=Scope.PERSONAL,
            owner=request.user,
            household__isnull=True,
            type=CategoryType.EXPENSE,
        ).order_by("name")
    )
    personal_income_cats = list(
        Category.objects.filter(
            scope=Scope.PERSONAL,
            owner=request.user,
            household__isnull=True,
            type=CategoryType.INCOME,
        ).order_by("name")
    )
    pending_logs = list(
        IngestLog.objects.filter(user=request.user, status=IngestStatus.PENDING)
        .order_by("-created_at")[:20]
    )
    recent_logs = list(
        IngestLog.objects.select_related("transaction", "transaction__wallet")
        .filter(user=request.user)
        .order_by("-created_at")[:25]
    )

    notify_url = request.build_absolute_uri(reverse("transactions:api_ingest_notification"))
    slip_url = request.build_absolute_uri(reverse("transactions:api_ingest_slip"))

    return render(
        request,
        "transactions/auto_ingest.html",
        {
            "token_obj": token_obj,
            "notify_url": notify_url,
            "slip_url": slip_url,
            "personal_wallets": personal_wallets,
            "personal_expense_cats": personal_expense_cats,
            "personal_income_cats": personal_income_cats,
            "pending_logs": pending_logs,
            "recent_logs": recent_logs,
            "preview_result": request.session.pop("auto_ingest_preview", None),
        },
    )


@login_required
@require_POST
def auto_ingest_settings(request):
    token_obj = IngestService.get_or_create_token(request.user)
    token_obj.is_active = request.POST.get("is_active") == "on"
    token_obj.auto_save = request.POST.get("auto_save") == "on"

    wallet_id = (request.POST.get("default_wallet") or "").strip()
    if wallet_id.isdigit():
        wallet = Wallet.objects.filter(
            id=int(wallet_id),
            scope=Scope.PERSONAL,
            owner=request.user,
            household__isnull=True,
            is_archived=False,
        ).first()
        if wallet:
            token_obj.default_wallet = wallet

    exp_cat_id = (request.POST.get("default_expense_category") or "").strip()
    if exp_cat_id.isdigit():
        exp_cat = Category.objects.filter(
            id=int(exp_cat_id),
            scope=Scope.PERSONAL,
            owner=request.user,
            household__isnull=True,
            type=CategoryType.EXPENSE,
        ).first()
        if exp_cat:
            token_obj.default_expense_category = exp_cat

    inc_cat_id = (request.POST.get("default_income_category") or "").strip()
    if inc_cat_id.isdigit():
        inc_cat = Category.objects.filter(
            id=int(inc_cat_id),
            scope=Scope.PERSONAL,
            owner=request.user,
            household__isnull=True,
            type=CategoryType.INCOME,
        ).first()
        if inc_cat:
            token_obj.default_income_category = inc_cat

    token_obj.save()
    messages.success(request, "บันทึกการตั้งค่ารับแจ้งเตือนแล้ว")
    return redirect("transactions:auto_ingest")


@login_required
@require_POST
def auto_ingest_rotate_token(request):
    IngestService.rotate_token(request.user)
    messages.success(request, "สร้างโทเคนใหม่แล้ว อย่าลืมอัปเดตใน iOS Shortcuts")
    return redirect("transactions:auto_ingest")


@login_required
@require_POST
def auto_ingest_test(request):
    token_obj = IngestService.get_or_create_token(request.user)
    raw_text = (request.POST.get("raw_text") or "").strip()
    raw_title = (request.POST.get("raw_title") or "").strip()
    qr_payload = (request.POST.get("qr_payload") or "").strip()
    is_slip = request.POST.get("mode") == "slip"
    action = request.POST.get("action") or "preview"

    if not raw_text:
        messages.error(request, "กรุณาวางข้อความแจ้งเตือนหรือข้อความจากสลิป")
        return redirect("transactions:auto_ingest")

    if action == "save":
        res = IngestService.ingest(
            token_obj,
            raw_text=raw_text,
            raw_title=raw_title,
            source="web_slip" if is_slip else "web_test",
            qr_payload=qr_payload,
            is_slip=is_slip,
            dry_run=False,
        )
        if res.status == IngestStatus.SAVED:
            messages.success(request, res.message)
        elif res.status in {IngestStatus.PENDING, IngestStatus.DUPLICATE}:
            messages.warning(request, res.message)
        else:
            messages.error(request, res.message)
        return redirect("transactions:auto_ingest")

    res = IngestService.ingest(
        token_obj,
        raw_text=raw_text,
        raw_title=raw_title,
        source="web_slip" if is_slip else "web_test",
        qr_payload=qr_payload,
        is_slip=is_slip,
        dry_run=True,
    )
    request.session["auto_ingest_preview"] = {
        "ok": res.parsed is not None,
        "message": res.message,
        "tx_type": res.parsed.tx_type if res.parsed else "",
        "amount": f"{res.parsed.amount:,.2f}" if res.parsed else "",
        "bank_code": res.parsed.bank_code if res.parsed else "",
        "note": res.parsed.note if res.parsed else "",
        "ref": res.parsed.ref if res.parsed else "",
        "wallet": res.matched_wallet.name if res.matched_wallet else "",
        "category": res.matched_category.name if res.matched_category else "",
        "raw_text": raw_text,
        "raw_title": raw_title,
        "mode": "slip" if is_slip else "sms",
    }
    return redirect("transactions:auto_ingest")


@login_required
@require_POST
def auto_ingest_approve(request, pk: int):
    wallet_id = request.POST.get("wallet")
    category_id = request.POST.get("category")
    try:
        tx = IngestService.approve_pending(
            request.user,
            pk,
            wallet_id=int(wallet_id) if wallet_id and wallet_id.isdigit() else None,
            category_id=int(category_id) if category_id and category_id.isdigit() else None,
        )
    except PermissionDenied:
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")
    except ValidationError as exc:
        messages.error(request, exc.message)
        return redirect("transactions:auto_ingest")

    sign = "+" if tx.type == TransactionType.INCOME else "-"
    messages.success(request, f"ยืนยันบันทึกแล้ว · {sign}{tx.amount:,.2f} ฿")
    return redirect("transactions:auto_ingest")


@login_required
@require_POST
def auto_ingest_dismiss(request, pk: int):
    try:
        IngestService.dismiss_pending(request.user, pk)
    except PermissionDenied:
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")
    messages.success(request, "ข้ามรายการแล้ว")
    return redirect("transactions:auto_ingest")

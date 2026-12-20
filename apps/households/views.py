"""Views for household management and workspace switching."""

from __future__ import annotations

import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from apps.households.forms import HouseholdCreateForm, HouseholdJoinForm
from apps.households.middleware import SESSION_KEY
from apps.households.models import HouseholdMember
from apps.households.services import HouseholdService


def _htmx_toast_response(message: str, level: str = "success", status: int = 200) -> HttpResponse:
    response = HttpResponse("", status=status)
    # Keep header ASCII-escaped JSON so Django does not RFC-2047 base64-encode Thai text.
    response["HX-Trigger"] = json.dumps(
        {"showToast": {"message": message, "level": level}},
    )
    return response


@login_required
@require_GET
def manage(request):
    memberships = list(
        HouseholdMember.objects.select_related("household", "household__created_by")
        .filter(user=request.user)
        .order_by("household__name")
    )
    households_data = []
    for m in memberships:
        members = list(
            HouseholdMember.objects.select_related("user")
            .filter(household=m.household)
            .order_by("role", "joined_at")
        )
        households_data.append(
            {
                "household": m.household,
                "membership": m,
                "members": members,
                "is_owner": m.role == "OWNER",
                "is_active": (
                    request.workspace.is_household
                    and request.workspace.household_id == m.household_id
                ),
            }
        )

    return render(
        request,
        "households/manage.html",
        {
            "households_data": households_data,
            "create_form": HouseholdCreateForm(),
            "join_form": HouseholdJoinForm(),
        },
    )


@login_required
@require_POST
def create_household(request):
    form = HouseholdCreateForm(request.POST)
    if not form.is_valid():
        messages.error(request, "กรุณาระบุชื่อบ้าน")
        return redirect("households:manage")

    try:
        household = HouseholdService.create_household(request.user, form.cleaned_data["name"])
    except ValidationError as exc:
        messages.error(request, exc.message)
        return redirect("households:manage")

    request.session[SESSION_KEY] = f"household:{household.id}"
    messages.success(request, "สร้างบ้านแล้ว")
    return redirect("households:manage")


@login_required
@require_POST
def join_household(request):
    form = HouseholdJoinForm(request.POST)
    if not form.is_valid():
        messages.error(request, "กรุณาระบุรหัสเชิญ")
        return redirect("households:manage")

    try:
        membership = HouseholdService.join_by_code(
            request.user,
            form.cleaned_data["invite_code"],
        )
    except ValidationError as exc:
        messages.error(request, exc.message)
        return redirect("households:manage")

    request.session[SESSION_KEY] = f"household:{membership.household_id}"
    messages.success(request, "เข้าร่วมบ้านแล้ว")
    return redirect("households:manage")


@login_required
@require_POST
def switch_workspace(request):
    target = (request.POST.get("workspace") or "personal").strip()
    if target == "personal":
        request.session[SESSION_KEY] = "personal"
    elif target.startswith("household:"):
        hh_id_str = target.split(":", 1)[1].strip()
        if not hh_id_str.isdigit():
            if request.htmx:
                return _htmx_toast_response("พื้นที่ไม่ถูกต้อง", "error", status=400)
            messages.error(request, "พื้นที่ไม่ถูกต้อง")
            return redirect("analytics:dashboard")
        hh_id = int(hh_id_str)
        exists = HouseholdMember.objects.filter(user=request.user, household_id=hh_id).exists()
        if not exists:
            if request.htmx:
                return _htmx_toast_response("ไม่มีสิทธิ์เข้าถึง", "error", status=403)
            return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")
        request.session[SESSION_KEY] = f"household:{hh_id}"
    else:
        if request.htmx:
            return _htmx_toast_response("พื้นที่ไม่ถูกต้อง", "error", status=400)
        messages.error(request, "พื้นที่ไม่ถูกต้อง")
        return redirect("analytics:dashboard")

    if request.htmx:
        response = HttpResponse("")
        response["HX-Refresh"] = "true"
        return response

    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER")
    if next_url:
        return redirect(next_url)
    return redirect(reverse("analytics:dashboard"))


@login_required
@require_POST
def regenerate_code(request, pk: int):
    try:
        HouseholdService.regenerate_invite_code(request.user, pk)
    except PermissionDenied:
        if request.htmx:
            return _htmx_toast_response("ไม่มีสิทธิ์เข้าถึง", "error", status=403)
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")
    except ValidationError as exc:
        messages.error(request, exc.message)
        return redirect("households:manage")

    messages.success(request, "เปลี่ยนรหัสเชิญแล้ว")
    return redirect("households:manage")


@login_required
@require_POST
def remove_member(request, pk: int, user_id: int):
    try:
        msg = HouseholdService.remove_member(request.user, pk, user_id)
    except PermissionDenied:
        if request.htmx:
            return _htmx_toast_response("ไม่มีสิทธิ์เข้าถึง", "error", status=403)
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")
    except ValidationError as exc:
        messages.error(request, exc.message)
        return redirect("households:manage")

    if (
        request.user.id == user_id
        and request.session.get(SESSION_KEY) == f"household:{pk}"
    ):
        request.session[SESSION_KEY] = "personal"

    messages.success(request, msg)
    return redirect("households:manage")


@login_required
@require_POST
def change_role(request, pk: int, user_id: int):
    new_role = (request.POST.get("role") or "").strip().upper()
    try:
        HouseholdService.change_role(request.user, pk, user_id, new_role)
    except PermissionDenied:
        if request.htmx:
            return _htmx_toast_response("ไม่มีสิทธิ์เข้าถึง", "error", status=403)
        return HttpResponseForbidden("ไม่มีสิทธิ์เข้าถึง")
    except ValidationError as exc:
        messages.error(request, exc.message)
        return redirect("households:manage")

    messages.success(request, "อัปเดตบทบาทแล้ว")
    return redirect("households:manage")

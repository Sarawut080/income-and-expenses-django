"""Workspace context middleware resolving active PERSONAL or HOUSEHOLD scope."""

from __future__ import annotations

from dataclasses import dataclass

from apps.accounts.models import Scope
from apps.households.models import Household, HouseholdMember

SESSION_KEY = "active_workspace"


@dataclass(frozen=True)
class WorkspaceContext:
    """Resolved workspace attached to every request as ``request.workspace``."""

    scope: str
    household: Household | None
    membership: HouseholdMember | None
    label: str
    session_key: str

    @property
    def is_household(self) -> bool:
        return self.scope == Scope.HOUSEHOLD and self.household is not None

    @property
    def is_personal(self) -> bool:
        return not self.is_household

    @property
    def household_id(self) -> int | None:
        return self.household.id if self.household else None

    @property
    def is_owner(self) -> bool:
        return bool(self.membership and self.membership.role == "OWNER")


def make_personal_workspace() -> WorkspaceContext:
    """Return a clean personal workspace context."""
    return WorkspaceContext(
        scope=Scope.PERSONAL,
        household=None,
        membership=None,
        label="ส่วนตัว",
        session_key="personal",
    )


def resolve_workspace(request) -> WorkspaceContext:
    """Resolve the active workspace for the request user from session."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return make_personal_workspace()

    raw_value = request.session.get(SESSION_KEY)
    if raw_value and isinstance(raw_value, str) and raw_value.startswith("household:"):
        hh_id_str = raw_value.split(":", 1)[1].strip()
        if hh_id_str.isdigit():
            hh_id = int(hh_id_str)
            membership = (
                HouseholdMember.objects.select_related("household")
                .filter(user=user, household_id=hh_id)
                .first()
            )
            if membership:
                return WorkspaceContext(
                    scope=Scope.HOUSEHOLD,
                    household=membership.household,
                    membership=membership,
                    label=membership.household.name,
                    session_key=f"household:{membership.household_id}",
                )
        # Stale or unauthorized household reference: reset safely to personal.
        request.session[SESSION_KEY] = "personal"

    if raw_value is None and user.default_scope == Scope.HOUSEHOLD:
        first_membership = (
            HouseholdMember.objects.select_related("household")
            .filter(user=user)
            .order_by("joined_at")
            .first()
        )
        if first_membership:
            request.session[SESSION_KEY] = f"household:{first_membership.household_id}"
            return WorkspaceContext(
                scope=Scope.HOUSEHOLD,
                household=first_membership.household,
                membership=first_membership,
                label=first_membership.household.name,
                session_key=f"household:{first_membership.household_id}",
            )

    return make_personal_workspace()


class WorkspaceContextMiddleware:
    """Attach the active ``WorkspaceContext`` to ``request.workspace``."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.workspace = resolve_workspace(request)
        return self.get_response(request)

"""Domain services for households, membership, and invite codes."""

from __future__ import annotations

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from apps.households.models import (
    Household,
    HouseholdMember,
    HouseholdRole,
    generate_invite_code,
    seed_default_household_data,
)


def _generate_unique_invite_code() -> str:
    """Generate an invite code guaranteed unique against existing households."""
    for _ in range(20):
        code = generate_invite_code()
        if not Household.objects.filter(invite_code=code).exists():
            return code
    raise ValidationError("ไม่สามารถสร้างรหัสเชิญได้ กรุณาลองใหม่")


class HouseholdService:
    """Business operations for shared household management."""

    @staticmethod
    @transaction.atomic
    def create_household(user, name: str) -> Household:
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValidationError("กรุณาระบุชื่อบ้าน")

        household = Household.objects.create(
            name=clean_name,
            invite_code=_generate_unique_invite_code(),
            created_by=user,
        )
        HouseholdMember.objects.create(
            household=household,
            user=user,
            role=HouseholdRole.OWNER,
        )
        seed_default_household_data(household, user)
        return household

    @staticmethod
    @transaction.atomic
    def join_by_code(user, invite_code: str) -> HouseholdMember:
        code = (invite_code or "").strip().upper()
        if not code:
            raise ValidationError("กรุณาระบุรหัสเชิญ")

        household = Household.objects.filter(invite_code__iexact=code).first()
        if not household:
            raise ValidationError("ไม่พบบ้านที่ใช้รหัสเชิญนี้")

        existing = HouseholdMember.objects.filter(household=household, user=user).first()
        if existing:
            raise ValidationError("คุณเป็นสมาชิกบ้านนี้อยู่แล้ว")

        return HouseholdMember.objects.create(
            household=household,
            user=user,
            role=HouseholdRole.MEMBER,
        )

    @staticmethod
    def require_member(user, household_id: int) -> HouseholdMember:
        membership = (
            HouseholdMember.objects.select_related("household")
            .filter(household_id=household_id, user=user)
            .first()
        )
        if not membership:
            raise PermissionDenied("ไม่มีสิทธิ์เข้าถึง")
        return membership

    @staticmethod
    def require_owner(user, household_id: int) -> HouseholdMember:
        membership = HouseholdService.require_member(user, household_id)
        if membership.role != HouseholdRole.OWNER:
            raise PermissionDenied("เฉพาะเจ้าของบ้านเท่านั้น")
        return membership

    @staticmethod
    @transaction.atomic
    def regenerate_invite_code(actor, household_id: int) -> Household:
        membership = HouseholdService.require_owner(actor, household_id)
        household = membership.household
        household.invite_code = _generate_unique_invite_code()
        household.save(update_fields=["invite_code"])
        return household

    @staticmethod
    @transaction.atomic
    def remove_member(actor, household_id: int, target_user_id: int) -> str:
        """Remove a member (OWNER) or leave the household (self-leave)."""
        actor_membership = HouseholdService.require_member(actor, household_id)
        target_membership = (
            HouseholdMember.objects.select_related("user")
            .filter(household_id=household_id, user_id=target_user_id)
            .first()
        )
        if not target_membership:
            raise ValidationError("ไม่พบสมาชิกนี้")

        is_self = actor.id == target_user_id
        if not is_self and actor_membership.role != HouseholdRole.OWNER:
            raise PermissionDenied("ไม่มีสิทธิ์เข้าถึง")

        if target_membership.role == HouseholdRole.OWNER:
            owner_count = HouseholdMember.objects.filter(
                household_id=household_id,
                role=HouseholdRole.OWNER,
            ).count()
            if owner_count <= 1:
                raise ValidationError("ต้องมีเจ้าของบ้านอย่างน้อย 1 คน")

        target_membership.delete()
        return "ออกจากบ้านแล้ว" if is_self else "ลบสมาชิกแล้ว"

    @staticmethod
    @transaction.atomic
    def change_role(
        actor,
        household_id: int,
        target_user_id: int,
        new_role: str,
    ) -> HouseholdMember:
        HouseholdService.require_owner(actor, household_id)
        if new_role not in (HouseholdRole.OWNER, HouseholdRole.MEMBER):
            raise ValidationError("บทบาทไม่ถูกต้อง")

        target_membership = (
            HouseholdMember.objects.select_related("user")
            .filter(household_id=household_id, user_id=target_user_id)
            .first()
        )
        if not target_membership:
            raise ValidationError("ไม่พบสมาชิกนี้")

        if (
            target_membership.role == HouseholdRole.OWNER
            and new_role == HouseholdRole.MEMBER
        ):
            owner_count = HouseholdMember.objects.filter(
                household_id=household_id,
                role=HouseholdRole.OWNER,
            ).count()
            if owner_count <= 1:
                raise ValidationError("ต้องมีเจ้าของบ้านอย่างน้อย 1 คน")

        target_membership.role = new_role
        target_membership.save(update_fields=["role"])
        return target_membership

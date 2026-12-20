from django.contrib import admin

from .models import Household, HouseholdMember


@admin.register(Household)
class HouseholdAdmin(admin.ModelAdmin):
    list_display = ("name", "invite_code", "created_by", "created_at")
    search_fields = ("name", "invite_code")
    readonly_fields = ("created_at",)


@admin.register(HouseholdMember)
class HouseholdMemberAdmin(admin.ModelAdmin):
    list_display = ("household", "user", "role", "joined_at")
    list_filter = ("role",)
    search_fields = ("household__name", "user__email", "user__username")

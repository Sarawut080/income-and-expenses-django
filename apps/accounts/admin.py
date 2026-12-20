from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "default_currency", "default_scope", "is_staff")
    list_filter = ("default_scope", "is_staff", "is_superuser", "is_active")
    fieldsets = BaseUserAdmin.fieldsets + (
        ("ตั้งค่าพื้นที่ใช้งาน", {"fields": ("default_currency", "default_scope")}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ("ข้อมูลเพิ่มเติม", {"fields": ("email", "default_currency", "default_scope")}),
    )

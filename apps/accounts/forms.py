"""Forms for user authentication, registration, and profile settings."""

from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.forms import UserCreationForm

from apps.accounts.models import Scope, User


class LoginForm(forms.Form):
    identifier = forms.CharField(
        label="อีเมลหรือชื่อผู้ใช้",
        max_length=150,
        widget=forms.TextInput(attrs={"autocomplete": "username"}),
    )
    password = forms.CharField(
        label="รหัสผ่าน",
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    def __init__(self, request=None, data=None, *args, **kwargs):
        self.request = request
        self.user_cache = None
        if data is not None and not data.get("identifier") and data.get("username"):
            data = data.copy()
            data["identifier"] = data["username"]
        super().__init__(data, *args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        identifier = (cleaned.get("identifier") or "").strip()
        password = cleaned.get("password") or ""

        if identifier and password:
            username = identifier
            if "@" in identifier:
                matched = User.objects.filter(email__iexact=identifier).first()
            else:
                matched = User.objects.filter(username__iexact=identifier).first()
            if matched:
                username = matched.username

            user = authenticate(self.request, username=username, password=password)
            if user is None:
                raise forms.ValidationError("ชื่อผู้ใช้ อีเมล หรือรหัสผ่านไม่ถูกต้อง")
            if not user.is_active:
                raise forms.ValidationError("บัญชีถูกระงับ")
            self.user_cache = user

        return cleaned

    def get_user(self):
        return self.user_cache


class RegisterForm(UserCreationForm):
    email = forms.EmailField(
        label="อีเมล",
        required=True,
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )
    first_name = forms.CharField(
        label="ชื่อแสดงผล",
        max_length=60,
        required=False,
    )

    class Meta:
        model = User
        fields = ["username", "email", "first_name"]

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("อีเมลนี้ถูกใช้งานแล้ว")
        return email


class SettingsForm(forms.ModelForm):
    default_currency = forms.ChoiceField(
        label="สกุลเงินหลัก",
        choices=[("THB", "THB (บาท)"), ("USD", "USD"), ("EUR", "EUR"), ("JPY", "JPY")],
    )
    default_scope = forms.ChoiceField(
        label="พื้นที่เริ่มต้น",
        choices=Scope.choices,
    )

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "default_currency", "default_scope"]
        labels = {
            "first_name": "ชื่อ",
            "last_name": "นามสกุล",
            "email": "อีเมล",
        }

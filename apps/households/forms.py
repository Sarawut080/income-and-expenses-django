"""Forms for household creation and invite code joining."""

from django import forms


class HouseholdCreateForm(forms.Form):
    name = forms.CharField(
        max_length=120,
        label="ชื่อบ้าน",
        widget=forms.TextInput(attrs={"placeholder": "เช่น บ้านสุขใจ"}),
    )


class HouseholdJoinForm(forms.Form):
    invite_code = forms.CharField(
        max_length=16,
        label="รหัสเชิญ",
        widget=forms.TextInput(attrs={"placeholder": "รหัส 8 ตัวอักษร"}),
    )

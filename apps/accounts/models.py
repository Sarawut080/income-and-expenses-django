from django.contrib.auth.models import AbstractUser
from django.db import models


class Scope(models.TextChoices):
    PERSONAL = "PERSONAL", "ส่วนตัว"
    HOUSEHOLD = "HOUSEHOLD", "บ้าน"


class User(AbstractUser):
    """Custom user model with unique email and workspace preferences."""

    email = models.EmailField(unique=True, verbose_name="อีเมล")
    default_currency = models.CharField(max_length=3, default="THB", verbose_name="สกุลเงินหลัก")
    default_scope = models.CharField(
        max_length=16,
        choices=Scope.choices,
        default=Scope.PERSONAL,
        verbose_name="พื้นที่เริ่มต้น",
    )

    class Meta:
        verbose_name = "ผู้ใช้"
        verbose_name_plural = "ผู้ใช้"

    def __str__(self) -> str:
        return self.email or self.username

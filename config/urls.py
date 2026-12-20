"""Root URL configuration."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
    path("households/", include("apps.households.urls")),
    path("transactions/", include("apps.transactions.urls")),
    path("", include("apps.analytics.urls")),
]

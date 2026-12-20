"""URL routes for analytics app."""

from django.urls import path

from apps.analytics import views

app_name = "analytics"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("calendar/", views.calendar_view, name="calendar"),
    path("calendar/day/<str:day_str>/", views.calendar_day, name="calendar_day"),
]

"""URL routes for households app."""

from django.urls import path

from apps.households import views

app_name = "households"

urlpatterns = [
    path("", views.manage, name="manage"),
    path("create/", views.create_household, name="create"),
    path("join/", views.join_household, name="join"),
    path("switch/", views.switch_workspace, name="switch"),
    path("<int:pk>/regenerate-code/", views.regenerate_code, name="regenerate_code"),
    path("<int:pk>/members/<int:user_id>/remove/", views.remove_member, name="remove_member"),
    path("<int:pk>/members/<int:user_id>/role/", views.change_role, name="change_role"),
]

# Source Attribution
# Reel News team: Connects signup, account settings, bookmark, and authentication routes.
# Integration: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

from django.contrib.auth import views as auth_views
from .forms import ResendPasswordResetForm
from django.urls import path
from . import views

urlpatterns = [
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("signup/", views.signup, name="signup"),

    # Bookmark management endpoints
    path(
        "bookmarks/<int:story_id>/add/",
        views.add_bookmark,
        name="add_bookmark",
    ),
    path(
        "bookmarks/<int:story_id>/remove/",
        views.remove_bookmark,
        name="remove_bookmark",
    ),
    path(
        "bookmarks/<int:story_id>/status/",
        views.bookmark_status,
        name="bookmark_status",
    ),
    path(
        "bookmarks/",
        views.list_bookmarks,
        name="list_bookmarks",
    ),
    path(
        "filter-sets/",
        views.saved_filter_sets,
        name="saved_filter_sets",
    ),
    path(
        "filter-sets/<int:filter_set_id>/",
        views.saved_filter_set_detail,
        name="saved_filter_set_detail",
    ),
    path("collections/", views.collections, name="collections"),
    path("collections/<int:collection_id>/", views.collection_detail, name="collection_detail"),
    path("collections/<int:collection_id>/stories/", views.collection_stories, name="collection_stories"),
    path(
        "collections/<int:collection_id>/stories/<int:story_id>/",
        views.collection_story_detail,
        name="collection_story_detail",
    ),

    path("password-reset/",
         auth_views.PasswordResetView.as_view(
             form_class=ResendPasswordResetForm,
             template_name="registration/password_reset_form.html"),
         name="password_reset"),
    path("password-reset/done/",
         auth_views.PasswordResetDoneView.as_view(
             template_name="registration/password_reset_done.html"),
         name="password_reset_done"),
    path("reset/<uidb64>/<token>/",
         auth_views.PasswordResetConfirmView.as_view(
             template_name="registration/password_reset_confirm.html"),
         name="password_reset_confirm"),
    path("reset/done/",
         auth_views.PasswordResetCompleteView.as_view(
             template_name="registration/password_reset_complete.html"),
         name="password_reset_complete"),

    # Logged-in account management
    path("settings/", views.account_settings, name="account_settings"),
    path("password/change/",
         auth_views.PasswordChangeView.as_view(
             template_name="registration/password_change_form.html"),
         name="password_change"),
    path("password/change/done/",
         auth_views.PasswordChangeDoneView.as_view(
             template_name="registration/password_change_done.html"),
         name="password_change_done"),
]

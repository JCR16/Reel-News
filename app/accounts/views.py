# Source Attribution
# Reel News team: Handles registration, account updates, and bookmark requests and responses.
# Integration: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

import json

from django.contrib.auth import get_user_model, login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.db import IntegrityError, transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods
from .forms import SignUpForm, UsernameForm, EmailChangeForm

from django.views.decorators.http import require_GET, require_POST

from stories.models import Story
from .services.saved_filter_sets import (
    SavedFilterSetError,
    create_filter_set,
    delete_filter_set,
    list_filter_sets,
    update_filter_set,
)
from .services.bookmark_manager import (
    bookmark_story,
    unbookmark_story,
    is_bookmarked,
    get_bookmarks,
)

from django.contrib import messages
from django.contrib.auth import get_user_model
from .forms import SignUpForm, ProfileForm


def signup(request):
    if request.method == "POST":
        form = SignUpForm(request.POST)

        if form.is_valid():
            try:
                # Save the account within a database transaction.
                with transaction.atomic():
                    user = form.save()

            except IntegrityError as error:
                # Identify the database constraint that was violated.
                constraint_name = getattr(
                    getattr(error.__cause__, "diag", None),
                    "constraint_name",
                    None,
                )

                # Handle simultaneous registrations using the same email.
                if constraint_name == "auth_user_email_unique_ci":
                    form.add_error(
                        "email",
                        "An account with this email address already exists.",
                    )

                # Do not hide unrelated database errors.
                else:
                    raise

            else:
                # Only log in after the account is successfully saved.
                login(request, user)
                return redirect("feed")

    else:
        form = SignUpForm()

    return render(request, "registration/signup.html", {"form": form})

@login_required
@require_POST
def add_bookmark(request, story_id):
    """
    Bookmark a story for the currently authenticated user.
    """

    try:
        bookmark, created = bookmark_story(
            request.user,
            story_id,
        )

    except Story.DoesNotExist:
        return JsonResponse(
            {"error": "Story not found."},
            status=404,
        )

    except ValueError as error:
        return JsonResponse(
            {"error": str(error)},
            status=400,
        )

    return JsonResponse({
        "story_id": story_id,
        "bookmarked": True,
        "created": created,
    }, status=201 if created else 200)

@login_required
@require_POST
def remove_bookmark(request, story_id):
    """
    Remove a story from the currently authenticated
    user's bookmarks.
    """

    # Remove the bookmark if it exists.
    removed = unbookmark_story(
        request.user,
        story_id,
    )

    # Return the resulting bookmark state.
    return JsonResponse({
        "story_id": story_id,
        "bookmarked": False,
        "removed": removed,
    }, status=200)

@login_required
@require_GET
def bookmark_status(request, story_id):
    """
    Check whether the currently authenticated user
    has bookmarked a particular story.
    """

    # Retrieve the user's bookmark status for this story.
    bookmarked = is_bookmarked(
        request.user,
        story_id,
    )

    # Return the current bookmark state.
    return JsonResponse({
        "story_id": story_id,
        "bookmarked": bookmarked,
    }, status=200)

@login_required
@require_GET
def list_bookmarks(request):
    """
    Retrieve the currently authenticated user's bookmarks,
    ordered from newest to oldest.
    """

    # Retrieve all publicly accessible bookmarked stories.
    bookmarks = get_bookmarks(request.user)

    # Convert the bookmark objects into JSON-compatible data.
    data = [
        {
            "story_id": bookmark.storyid_id,
            "story_status": bookmark.storyid.status,
            "published_revision_num": bookmark.storyid.publishedrevisionnum,
            "date_bookmarked": bookmark.datecreated.isoformat(),
        }
        for bookmark in bookmarks
    ]

    return JsonResponse({
        "count": len(data),
        "bookmarks": data,
    }, status=200)


def _saved_filter_set_error(error):
    response = {"error": str(error)}
    if error.errors:
        response["errors"] = error.errors
    return JsonResponse(response, status=error.status_code)


def _saved_filter_set_payload(request):
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, JsonResponse({
            "error": "Invalid JSON request body.",
            "errors": {"request": ["Provide a valid JSON object."]},
        }, status=400)
    if not isinstance(payload, dict):
        return None, JsonResponse({
            "error": "Invalid JSON request body.",
            "errors": {"request": ["Provide a valid JSON object."]},
        }, status=400)
    return payload, None


@login_required
@require_http_methods(["GET", "POST"])
def saved_filter_sets(request):
    if request.method == "GET":
        filter_sets = list_filter_sets(request.user)
        return JsonResponse({
            "count": len(filter_sets),
            "filter_sets": filter_sets,
        })

    payload, error_response = _saved_filter_set_payload(request)
    if error_response:
        return error_response
    try:
        filter_set = create_filter_set(request.user, payload)
    except SavedFilterSetError as error:
        return _saved_filter_set_error(error)
    return JsonResponse({"filter_set": filter_set}, status=201)


@login_required
@require_http_methods(["PATCH", "DELETE"])
def saved_filter_set_detail(request, filter_set_id):
    try:
        if request.method == "DELETE":
            delete_filter_set(request.user, filter_set_id)
            return HttpResponse(status=204)

        payload, error_response = _saved_filter_set_payload(request)
        if error_response:
            return error_response
        filter_set = update_filter_set(request.user, filter_set_id, payload)
    except SavedFilterSetError as error:
        return _saved_filter_set_error(error)
    return JsonResponse({"filter_set": filter_set})


@login_required
def account_settings(request):
    # Fresh copy so a failed form never changes the logged-in user object
    user = get_user_model().objects.get(pk=request.user.pk)
    username_form = UsernameForm(instance=user)
    email_form = EmailChangeForm(instance=user)
    password_form = PasswordChangeForm(user)

    if request.method == "POST":
        which = request.POST.get("form")

        if which == "username":
            username_form = UsernameForm(request.POST, instance=user)
            if username_form.is_valid():
                username_form.save()
                return redirect("account_settings")

        elif which == "email":
            email_form = EmailChangeForm(request.POST, instance=user)
            if email_form.is_valid():
                try:
                    with transaction.atomic():
                        email_form.save()
                    return redirect("account_settings")
                except IntegrityError:
                    email_form.add_error("email", "That email is already in use.")

        elif which == "password":
            password_form = PasswordChangeForm(user, request.POST)
            if password_form.is_valid():
                password_form.save()
                update_session_auth_hash(request, user)  # stay logged in
                return redirect("account_settings")

    return render(request, "registration/account_settings.html", {
        "username_form": username_form,
        "email_form": email_form,
        "password_form": password_form,
    })
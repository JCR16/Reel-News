# Source Attribution
# Reel News team: Handles registration, account updates, and bookmark requests and responses.
# Integration: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

import json
from functools import wraps

from django.contrib.auth import get_user_model, login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import HttpResponse, JsonResponse
from django.urls import reverse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods
from .forms import SignUpForm, UsernameForm, EmailChangeForm

from django.views.decorators.http import require_GET, require_POST

from stories.models import Story
from .services import collection_manager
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


def _json_object(request):
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, RecursionError):
        payload = None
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

    payload, error_response = _json_object(request)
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

        payload, error_response = _json_object(request)
        if error_response:
            return error_response
        filter_set = update_filter_set(request.user, filter_set_id, payload)
    except SavedFilterSetError as error:
        return _saved_filter_set_error(error)
    return JsonResponse({"filter_set": filter_set})


def _collection_endpoint(*methods):
    """Use Django session authentication and keep API errors in JSON."""
    def decorate(view):
        @wraps(view)
        def endpoint(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return JsonResponse({"error": "Authentication is required."}, status=401)
            if request.method not in methods:
                return JsonResponse(
                    {"error": "Method not allowed."}, status=405,
                    headers={"Allow": ", ".join(methods)},
                )
            try:
                return view(request, *args, **kwargs)
            except ValidationError as error:
                status = 400
                if isinstance(error, collection_manager.CollectionResourceNotFound):
                    status = 404
                elif isinstance(error, collection_manager.CollectionConflict):
                    status = 409
                response = {"error": error.messages[0]}
                if hasattr(error, "error_dict"):
                    response["errors"] = error.message_dict
                return JsonResponse(response, status=status)
        return endpoint
    return decorate


def _collection_data(collection):
    return {
        "id": collection.pk,
        "detail_url": reverse("saved_collection", args=[collection.pk]),
        "name": collection.name,
        "description": collection.description,
        "created_at": collection.createdat.isoformat(),
        "updated_at": collection.updatedat.isoformat(),
        "story_count": collection.story_count,
    }


def _collection_payload(request, allowed):
    payload, error = _json_object(request)
    if error:
        return None, error
    unknown = payload.keys() - allowed
    if unknown:
        raise ValidationError({"request": f"Unsupported field: {min(unknown)}."})
    return payload, None


@_collection_endpoint("GET", "POST")
def collections(request):
    if request.method == "GET":
        items = [_collection_data(item) for item in collection_manager.get_collections(request.user)]
        previews = collection_manager.get_collection_previews(request.user, secure=request.is_secure()) if items else {}
        for item in items:
            item["preview_images"] = previews.get(item["id"], [])
        if request.GET.get("include") == "memberships":
            story_ids = collection_manager.get_collection_story_ids(request.user)
            for item in items:
                item["story_ids"] = story_ids.get(item["id"], [])
                item["story_count"] = len(item["story_ids"])
        return JsonResponse({"count": len(items), "collections": items})

    payload, error = _collection_payload(request, {"name", "description"})
    if error:
        return error
    created = collection_manager.create_collection(
        request.user, payload.get("name"), payload.get("description"),
    )
    item = collection_manager.get_collection(request.user, created.pk)
    return JsonResponse({"collection": _collection_data(item)}, status=201)


@_collection_endpoint("GET", "PATCH", "DELETE")
def collection_detail(request, collection_id):
    if request.method == "DELETE":
        collection_manager.delete_collection(request.user, collection_id)
        return HttpResponse(status=204)
    if request.method == "PATCH":
        payload, error = _collection_payload(request, {"name", "description"})
        if error:
            return error
        collection_manager.update_collection(request.user, collection_id, **payload)
    item = collection_manager.get_collection(request.user, collection_id)
    return JsonResponse({"collection": _collection_data(item)})


@_collection_endpoint("GET", "POST")
def collection_stories(request, collection_id):
    if request.method == "GET":
        stories = [
            {
                "story_id": story.pk,
                "story_status": story.status,
                "published_revision_num": story.publishedrevisionnum,
                "added_at": story.addedat.isoformat(),
            }
            for story in collection_manager.get_collection_stories(request.user, collection_id)
        ]
        return JsonResponse({"count": len(stories), "stories": stories})

    payload, error = _collection_payload(request, {"storyID", "story_id"})
    if error:
        return error
    if len(payload) != 1:
        raise ValidationError({"story_id": "Provide exactly one story ID."})
    membership = collection_manager.add_story_to_collection(
        request.user, collection_id, payload.get("storyID", payload.get("story_id")),
    )
    return JsonResponse({"membership": {
        "collection_id": membership.collectionid,
        "story_id": membership.storyid,
        "added_at": membership.addedat.isoformat(),
    }}, status=201)


@_collection_endpoint("DELETE")
def collection_story_detail(request, collection_id, story_id):
    collection_manager.remove_story_from_collection(request.user, collection_id, story_id)
    return HttpResponse(status=204)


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

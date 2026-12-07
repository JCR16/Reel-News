from django.contrib.auth import login
from django.shortcuts import redirect, render
from django.db import IntegrityError, transaction
from .forms import SignUpForm

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from stories.models import Story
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

@login_required
def account_settings(request):
    # Use a fresh copy, so a failed form can't change request.user in memory.
    user = get_user_model().objects.get(pk=request.user.pk)

    if request.method == "POST":
        form = ProfileForm(request.POST, instance=user)

        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
            except IntegrityError as error:
                constraint_name = getattr(
                    getattr(error.__cause__, "diag", None),
                    "constraint_name",
                    None,
                )
                if constraint_name == "auth_user_email_unique_ci":
                    form.add_error(
                        "email",
                        "An account with this email address already exists.",
                    )
                else:
                    raise
            else:
                messages.success(request, "Your account was updated.")
                return redirect("account_settings")
    else:
        form = ProfileForm(instance=user)

    return render(request, "registration/account_settings.html", {"form": form})
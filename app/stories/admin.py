# Source Attribution
# Reel News team: Implements editorial admin screens and actions for story creation, revision, review, archiving, and deletion.
# Integration: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

from time import monotonic

from django.contrib import admin, messages
from django.contrib.admin.actions import delete_selected
from django.contrib.admin import helpers
from .models import Publisher, Article, Story, StoryRevision, RevisionArticle, Tag, StoryTag

from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import path, reverse
from django.utils.html import format_html_join, format_html
from django.utils.safestring import mark_safe
from django.http import Http404, HttpResponseNotAllowed, JsonResponse
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import URLValidator

from django.db import transaction
from django.db.models import F, Q


from .services.story_archiving import (
    archive_story,
    restore_story,
)

from .services.article_manager import find_existing_article
from .services.publisher_logo import (
    TOTAL_SECONDS as LOGO_LOOKUP_SECONDS,
    LogoIssue,
    discover_publisher_logo_result,
)

from .services.story_manager import (
    generate_and_save_story,
    generate_and_save_revision,
    regenerate_rejected_revision,
)
from .services.story_deletion import (
    delete_story,
    can_delete_story,
)
from .services.story_publication import (
    approve_revision,
    reject_revision,
    update_review_feedback,
)

from .forms import (
    ArticleAdminForm,
    ArticleFormSet,
    PublisherAdminForm,
    RevisionRejectionForm,
    StoryAdminForm,
    TagAdminForm,
)

import logging

logger = logging.getLogger(__name__)

@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    """
    Allows administrators to create, edit, and delete
    tags through Django Admin.
    """
    form = TagAdminForm
    
    # Show tag information in the Admin list.
    list_display = ("tagid", "name", "description")

    # Allow administrators to search tags by name.
    search_fields = ("name",)

    # Sort tags alphabetically.
    ordering = ("name",)

class PublisherLogoFilter(admin.SimpleListFilter):
    title = "Logo"
    parameter_name = "logo"
    has_logo = Q(logourl__regex=r"\S")

    def lookups(self, request, model_admin):
        return [("present", "Has logo"), ("missing", "Missing logo")]

    def queryset(self, request, queryset):
        if self.value() == "present":
            return queryset.filter(self.has_logo)
        if self.value() == "missing":
            return queryset.exclude(self.has_logo)
        return queryset



@admin.register(Publisher)
class PublisherAdmin(admin.ModelAdmin):
    """
    Customize how publishers appear in Django Admin.
    """
    form = PublisherAdminForm
    fields = (
        "name", "city", "region", "country",
        "landingpage", "logourl", "biascategory", "biassource",
    )

    # Display these columns in the publisher list.
    list_display = ("publisherid", "name", "biascategory", "formatted_location", "has_logo")

    # Allow administrators to search publishers by name.
    search_fields = ("name",)

    list_filter = ("biascategory", PublisherLogoFilter)

    @admin.display(boolean=True, description="Has logo")
    def has_logo(self, obj):
        return bool((obj.logourl or "").strip())

    actions = ("discover_missing_logos",)
    logo_batch_size = 3
    logo_budget_seconds = 18

    def get_urls(self):
        lookup = self.admin_site.admin_view(self.find_logo)
        return [
            path("find-logo/", lookup, name="stories_publisher_find_logo"),
            path("<int:object_id>/find-logo/", lookup, name="stories_publisher_find_logo"),
        ] + super().get_urls()

    def find_logo(self, request, object_id=None):
        """Preview a discovered URL without persisting any form data."""
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        if object_id is None:
            if not self.has_add_permission(request):
                raise PermissionDenied
        else:
            publisher = self.get_object(request, str(object_id))
            if publisher is None:
                raise Http404
            if not self.has_change_permission(request, publisher):
                raise PermissionDenied

        page = request.POST.get("landingpage", "").strip()
        if not page:
            return JsonResponse({"error": LogoIssue.MISSING}, status=400)
        validate_url = URLValidator(schemes=["http", "https"])
        try:
            validate_url(page)
        except ValidationError:
            return JsonResponse({"error": LogoIssue.INVALID}, status=400)

        try:
            result = discover_publisher_logo_result(page)
            if not result.url:
                return JsonResponse({"error": result.issue or LogoIssue.NO_ICON}, status=422)
            validate_url(result.url)
        except Exception:
            return JsonResponse({"error": LogoIssue.FAILED}, status=502)
        return JsonResponse({"url": result.url})

    @admin.action(permissions=["change"], description="Discover missing logos")
    def discover_missing_logos(self, request, queryset):
        if not self.has_change_permission(request):
            raise PermissionDenied

        deadline = monotonic() + self.logo_budget_seconds
        skipped = queryset.filter(PublisherLogoFilter.has_logo).count()
        discovered = failed = deferred = 0
        validate_url = URLValidator(schemes=["http", "https"])
        details = {}

        def report(outcome, reason, publisher):
            name = (publisher.name or "").strip() or f"Publisher #{publisher.pk}"
            details.setdefault((outcome, reason), []).append(name)

        # Only load full records for the batch. Finish reading names before any
        # network calls so no database cursor stays open during discovery.
        missing = queryset.exclude(PublisherLogoFilter.has_logo).order_by("pk")
        eligible = missing.filter(landingpage__regex=r"\S")
        for publisher in missing.exclude(landingpage__regex=r"\S").only("name"):
            skipped += 1
            report("Skipped", LogoIssue.MISSING, publisher)
        for publisher in eligible.only("name")[self.logo_batch_size:]:
            deferred += 1
            report("Deferred", "Batch limit reached", publisher)

        for publisher in eligible[:self.logo_batch_size]:
            if not self.has_change_permission(request, publisher):
                skipped += 1
                continue
            if monotonic() + LOGO_LOOKUP_SECONDS > deadline:
                deferred += 1
                report("Deferred", "Request time limit", publisher)
                continue

            page = publisher.landingpage.strip()
            try:
                validate_url(page)
            except ValidationError:
                failed += 1
                report("Failed", LogoIssue.INVALID, publisher)
                continue

            try:
                result = discover_publisher_logo_result(page)
                if result.issue == LogoIssue.BUSY:
                    deferred += 1
                    report("Deferred", LogoIssue.BUSY, publisher)
                    continue
                if not result.url:
                    failed += 1
                    report("Failed", result.issue or LogoIssue.NO_ICON, publisher)
                    continue
                validate_url(result.url)
                # Compare and update in one statement after the network call. Never
                # save a stale model instance over another editor's changes.
                updated = queryset.filter(
                    pk=publisher.pk,
                    landingpage=publisher.landingpage,
                    logourl=publisher.logourl,
                ).update(logourl=result.url)
            except ValidationError:
                failed += 1
                report("Failed", LogoIssue.NO_ICON, publisher)
            except Exception:
                logger.warning("Logo discovery failed for publisher %s.", publisher.pk)
                failed += 1
                report("Failed", LogoIssue.FAILED, publisher)
            else:
                if updated:
                    discovered += 1
                else:
                    skipped += 1

        for (outcome, reason), names in details.items():
            self.message_user(request, f"{outcome} ? {reason}: {', '.join(names)}", messages.WARNING)
        self.message_user(
            request,
            f"Logos: {discovered} discovered, {skipped} skipped, {failed} failed, "
            f"{deferred} deferred.",
            level=messages.WARNING if failed or deferred else messages.INFO,
        )


class ArticleUserFilter(admin.SimpleListFilter):
    def lookups(self, request, model_admin):
        username = f"{self.parameter_name}__username"
        users = model_admin.get_queryset(request).order_by(username).values_list(
            f"{self.parameter_name}_id", username
        ).distinct()
        return [
            (str(pk), name) if pk is not None else ("unknown", "Unknown")
            for pk, name in users
        ]

    def queryset(self, request, queryset):
        value = self.value()
        if value is None:
            return queryset
        if value == "unknown":
            return queryset.filter(**{f"{self.parameter_name}__isnull": True})
        try:
            user_id = int(value)
        except ValueError:
            return queryset.none()
        return queryset.filter(**{f"{self.parameter_name}_id": user_id})


class AddedByUserFilter(ArticleUserFilter):
    title = "Added by user"
    parameter_name = "added_by_user"


class ClassifiedByUserFilter(ArticleUserFilter):
    title = "Classified by user"
    parameter_name = "classified_by_user"


class ArticleBiasFilter(admin.SimpleListFilter):
    def lookups(self, request, model_admin):
        values = model_admin.get_queryset(request).order_by(self.field).values_list(
            self.field, flat=True
        ).distinct()
        # Keep literal stored labels separate from the combined NULL/blank choice.
        choices = [(f"value:{value}", value) for value in values if value]
        if len(choices) < len(values):
            choices.append(("missing", self.empty_label))
        return choices

    def queryset(self, request, queryset):
        value = self.value()
        if value is None:
            return queryset
        if value == "missing":
            return queryset.filter(Q(**{f"{self.field}__isnull": True}) | Q(**{self.field: ""}))
        return queryset.filter(**{self.field: value.removeprefix("value:")})


class ArticleBiasSourceFilter(ArticleBiasFilter):
    title = "Bias source"
    parameter_name = "bias_source"
    field = "biassource"
    empty_label = "Unknown"


class ArticleBiasCategoryFilter(ArticleBiasFilter):
    title = "Bias category"
    parameter_name = "bias_category"
    field = "biascategory"
    empty_label = "Unclassified"


class ArticlePoliticalFilter(admin.SimpleListFilter):
    title = "Is political"
    parameter_name = "is_political"

    def lookups(self, request, model_admin):
        return [("yes", "Yes"), ("no", "No"), ("unknown", "Unknown")]

    def queryset(self, request, queryset):
        values = {"yes": True, "no": False, "unknown": None}
        if self.value() not in values:
            return queryset
        return queryset.filter(ispolitical=values[self.value()])


class ArticlePublisherFilter(admin.RelatedFieldListFilter):
    template = "admin/stories/article/publisher_filter.html"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.title = "Publisher"


@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
    """
    Customize the article list and search functionality.
    """

    # Columns displayed in the article list.
    list_display = (
        "articleid",
        "title",
        "publisher_name",
        "datepublished",
        "dateaccessed",
    )

    # Search by article title or publisher name.
    search_fields = ("title", "publisherid__name")

    # Keep attribution and classification filters alongside publisher and dates.
    list_filter = (
        ("publisherid", ArticlePublisherFilter),
        "datepublished",
        "dateaccessed",
        AddedByUserFilter,
        ClassifiedByUserFilter,
        ArticleBiasSourceFilter,
        ArticleBiasCategoryFilter,
        ArticlePoliticalFilter,
    )

    # Search for publishers by name when adding an article.
    autocomplete_fields = ("publisherid",)
    form = ArticleAdminForm
    readonly_fields = (
        "added_by_user", "classified_by_user", "biassource", "biasconfidence",
        "hash", "aibiasscore", "bias_source", "bias_confidence", "ai_bias_score",
    )

    fieldsets = (
        ("Article Information", {"fields": (
            "title", "publisherid", "link", "hash",
            "dateaccessed", "datepublished", "lastchecked", "added_by_user",
        )}),
        ("Classification", {
            "fields": ("ispolitical", "biascategory", "biasjustification"),
        }),
        ("Classification Metadata", {
            "classes": ("collapse",),
            "fields": ("bias_source", "bias_confidence", "ai_bias_score", "classified_by_user"),
        }),
    )

    class Media:
        css = {"all": ("stories/css/article-admin.css",)}
        js = ("stories/js/article-dates.js",)

    @admin.display(description="Bias source")
    def bias_source(self, obj):
        return obj.biassource

    @admin.display(description="Bias confidence")
    def bias_confidence(self, obj):
        return obj.biasconfidence

    @admin.display(description="AI bias score")
    def ai_bias_score(self, obj):
        return obj.aibiasscore

    def save_model(self, request, obj, form, change):
        user = getattr(request, "user", None)
        actor = user if getattr(user, "is_authenticated", False) else None
        if not change:
            obj.added_by_user = actor

        if form is not None and form.classification_changed:
            if obj.biascategory:
                obj.biassource = "manual"
                obj.classified_by_user = actor
                obj.aibiasscore = None
                obj.biasconfidence = None
            elif "biascategory" in form.changed_data:
                obj.biassource = None
                obj.classified_by_user = None
                obj.aibiasscore = None
                obj.biasconfidence = None
                obj.biasjustification = None
        super().save_model(request, obj, form, change)

    @admin.display(description="Publisher", ordering="publisherid__name")
    def publisher_name(self, obj):
        # Display the publisher's name instead of its ID.
        return obj.publisherid.name if obj.publisherid else "Unknown"

class CurrentRevisionStatusFilter(admin.SimpleListFilter):
    """
    Filter stories by the status of their current revision.

    This is separate from Story.status because a published
    story may have a newer Draft or Rejected revision.
    """

    title = "current revision status"
    parameter_name = "current_revision_status"

    def lookups(self, request, model_admin):
        # Options displayed in the Django Admin sidebar.
        return [
            ("Draft", "Draft (Awaiting Review)"),
            ("Rejected", "Rejected (Needs Changes)"),
            ("Published", "Published"),
        ]

    def queryset(self, request, queryset):
        # Return all stories when no filter is selected.
        if self.value() is None:
            return queryset

        # Find stories whose current revision matches the
        # selected status.
        return queryset.filter(
            revisions__revisionnum=F("currentrevisionnum"),
            revisions__status=self.value(),
        )

class RevisionAttributionFilter(admin.SimpleListFilter):
    """Limit both sidebar choices and matches to the relevant revision."""

    revision_number = F("storyid__currentrevisionnum")

    def lookups(self, request, model_admin):
        stories = model_admin.get_queryset(request)
        revisions = StoryRevision.objects.using(stories.db).filter(
            storyid_id__in=stories.values("pk"),
            revisionnum=self.revision_number,
        )
        if self.field == "generation_model":
            models = revisions.exclude(generation_model__isnull=True).exclude(
                generation_model=""
            ).order_by("generation_model").values_list("generation_model", flat=True).distinct()
            # Keep real identifiers separate from the missing-value option.
            choices = [(f"model:{model}", model) for model in models]
        else:
            username = f"{self.field}__username"
            users = revisions.filter(**{f"{self.field}__isnull": False}).order_by(
                username
            ).values_list(f"{self.field}_id", username).distinct()
            choices = [(str(pk), name) for pk, name in users]

        choices.append(("unknown", "Unknown"))
        if self.field == "reviewed_by_user":
            choices.append(("not_reviewed", "Not reviewed"))
        return choices

    def queryset(self, request, queryset):
        value = self.value()
        if value is None:
            return queryset

        revisions = StoryRevision.objects.filter(revisionnum=self.revision_number)
        if value == "unknown":
            # Excluding known rows also covers stories missing the revision itself.
            known = Q(**{f"{self.field}__isnull": False})
            if self.field == "generation_model":
                known &= ~Q(generation_model="")
            elif self.field == "reviewed_by_user":
                known |= Q(status="Draft")
            return queryset.exclude(pk__in=revisions.filter(known).values("storyid_id"))

        if self.field == "reviewed_by_user" and value == "not_reviewed":
            matches = revisions.filter(status="Draft", reviewed_by_user__isnull=True)
        elif self.field == "generation_model":
            matches = revisions.filter(generation_model=value.removeprefix("model:"))
        else:
            try:
                user_id = int(value)
            except ValueError:
                return queryset.none()
            matches = revisions.filter(**{f"{self.field}_id": user_id})
        return queryset.filter(pk__in=matches.values("storyid_id"))


class StoryCreatorFilter(RevisionAttributionFilter):
    title = "story creator"
    parameter_name = "story_creator"
    field = "created_by_user"
    revision_number = 1


class CurrentRevisionGenerationModelFilter(RevisionAttributionFilter):
    title = "current revision generation model"
    parameter_name = "current_revision_generation_model"
    field = "generation_model"


class CurrentRevisionReviewerFilter(RevisionAttributionFilter):
    title = "current revision reviewer"
    parameter_name = "current_revision_reviewer"
    field = "reviewed_by_user"


class PublicationStateFilter(admin.SimpleListFilter):
    """
    Filter stories based on whether they have a published revision.

    A story can have a published revision even when its
    current working revision is Draft or Rejected.
    """

    title = "publication state"
    parameter_name = "publication_state"

    def lookups(self, request, model_admin):
        return [
            ("published", "Has Published Revision"),
            ("unpublished", "Never Published"),
        ]

    def queryset(self, request, queryset):
        if self.value() == "published":
            # Stories with an approved revision.
            return queryset.filter(publishedrevisionnum__isnull=False)

        if self.value() == "unpublished":
            # Stories that have never had an approved revision.
            return queryset.filter(publishedrevisionnum__isnull=True)

        # No publication state filter selected.
        return queryset

class StoryTagFilter(admin.SimpleListFilter):
    """
    Filter stories by their assigned tags.
    """

    title = "story tag"
    parameter_name = "story_tag"

    def lookups(self, request, model_admin):
        # Display all available tags in the filter sidebar.
        return [
            (str(tag.tagid), tag.name)
            for tag in Tag.objects.order_by("name")
        ]

    def queryset(self, request, queryset):
        # Return all stories when no tag is selected.
        if self.value() is None:
            return queryset

        # Find stories associated with the selected tag.
        matching_story_ids = StoryTag.objects.filter(
            tagid_id=self.value()
        ).values("storyid_id")

        return queryset.filter(
            storyid__in=matching_story_ids
        )
    
@admin.register(Story)
class StoryAdmin(admin.ModelAdmin):
    """
    Customize how stories appear in Django Admin.
    """
    form = StoryAdminForm

    # Custom confirmation pages for permanent story deletion.
    delete_confirmation_template = (
        "admin/stories/story/delete_confirmation.html"
    )

    delete_selected_confirmation_template = (
        "admin/stories/story/delete_selected_confirmation.html"
    )

    # Register an action in the Story list's Actions dropdown.
    actions = [
        "approve_revision",
        "archive_selected_stories",
        "restore_selected_stories",
        "delete_selected_stories",
    ]

    # Display story information, including its current headline,
    # so editors can identify stories without opening them.
    list_display = (
        "storyid",
        "current_headline",
        "currentrevisionnum",
        "current_revision_status",
        "status",
        "datecreated",
        "datemodified",
    )

    # Filter by current revision status, overall story status,
    # and creation date.
    list_filter = (
        CurrentRevisionStatusFilter,
        PublicationStateFilter,
        StoryTagFilter,
        StoryCreatorFilter,
        CurrentRevisionGenerationModelFilter,
        CurrentRevisionReviewerFilter,
        "status",
        "datecreated",
    )

    # Keep Django Admin's search bar visible.
    # Actual searching is handled by get_search_results().
    search_fields = ("storyid",)

    # Prevent accidental changes to automatically managed fields.
    readonly_fields = (
        "status",
        "currentrevisionnum",
        "publishedrevisionnum",
        "story_creator",
        "datecreated",
        "datemodified",
        "current_revision_metadata",
        "current_headline",
        "current_summary",
        "current_sources",
        "current_review_feedback",
        "published_revision_metadata",
        "published_headline",
        "published_summary",
        "published_sources",
    )

    fieldsets = [
        (
            "Story Information",
            {
                "fields": [
                    "status",
                    "imageurl",
                    "story_creator",
                    "datecreated",
                    "datemodified",
                ],
            },
        ),
        (
            "Story Tags",
            {
                "classes": ["collapse"],
                "fields": ("tags",),
                "description": "Assign categories and topics to this story.",
            },
        ),
        (
            "Current Revision",
            {
                "fields": [
                    "editing_revision",
                    "editing_revision_status",
                    "currentrevisionnum",
                    "current_headline",
                    "current_summary",
                    "current_sources",
                    "review_feedback",
                    "current_revision_metadata",
                ],
            },
        ),
        (
            "Published Revision",
            {
                "classes": ["collapse"],
                "fields": [
                    "publishedrevisionnum",
                    "published_headline",
                    "published_summary",
                    "published_sources",
                    "published_revision_metadata",
                ],
            },
        ),
    ]

    def get_urls(self):
        """
        Add custom URLs for generating stories and revisions.
        """

        # Preserve Django Admin's existing URLs.
        urls = super().get_urls()

        custom_urls = [
            # Check whether an article already exists and has a classification.
            path(
                "check-article/",
                self.admin_site.admin_view(self.check_article_view),
                name="stories_story_check_article",
            ),

            # Generate a completely new story.
            path(
                "generate/",
                self.admin_site.admin_view(self.generate_story_view),
                name="stories_story_generate",
            ),

            # Generate a new revision for an existing story.
            path(
                "<int:story_id>/generate-revision/",
                self.admin_site.admin_view(self.generate_revision_view),
                name="stories_story_generate_revision",
            ),

            # View all generated revisions of an existing story.
            path(
                "<int:story_id>/revisions/",
                self.admin_site.admin_view(self.revision_history_view),
                name="stories_story_revision_history",
            ),
            # Approve the current revision of a story.
            path(
                "<int:story_id>/approve-revision/",
                self.admin_site.admin_view(self.approve_revision_view),
                name="stories_story_approve_revision",
            ),

            # Reject the current revision and collect feedback.
            path(
                "<int:story_id>/reject-revision/",
                self.admin_site.admin_view(self.reject_revision_view),
                name="stories_story_reject_revision",
            ),
            path(
                "<int:story_id>/regenerate-rejected/",
                self.admin_site.admin_view(self.regenerate_rejected_view),
                name="stories_story_regenerate_rejected",
            ),
            # Archive an existing published story.
            path(
                "<int:story_id>/archive/",
                self.admin_site.admin_view(self.archive_story_view),
                name="stories_story_archive",
            ),

            # Restore an archived story.
            path(
                "<int:story_id>/restore/",
                self.admin_site.admin_view(self.restore_story_view),
                name="stories_story_restore",
            ),

        ]

        # Custom URLs must come before Django's default URLs.
        return custom_urls + urls

    def check_article_view(self, request):
        """
        Check whether an article already exists and retrieve
        its current bias classification.
        """

        # Only allow POST requests.
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])

        # Verify that the administrator has permission.
        if not self.has_change_permission(request):
            return JsonResponse({"error": "Permission denied."}, status=403)

        # Retrieve the article text submitted by the admin interface.
        text = request.POST.get("text", "").strip()

        # Avoid checking the database if no article text was provided.
        if not text:
            return JsonResponse({"status": "empty"})

        # Check for an existing article using its content hash.
        article = find_existing_article(text)

        # New article.
        if article is None:
            return JsonResponse({"status": "new"})

        # Existing article without a classification.
        if not article.biascategory:
            return JsonResponse({"status": "unrated"})

        # Existing article with a classification.
        return JsonResponse({
            "status": "existing",
            "label": article.biascategory,
            "confidence": article.biasconfidence,
        })

    def get_actions(self, request):
        """
        Replace Django's default bulk deletion action with
        our lifecycle-aware deletion action.
        """

        actions = super().get_actions(request)

        # Remove Django's original bulk deletion action.
        actions.pop("delete_selected", None)

        return actions

    def generate_story_view(self, request):
        """
        Collect source articles, generate a story using Gemini,
        and save the resulting story and revision to PostgreSQL.
        """

        # Require permission to create new stories.
        if not super().has_add_permission(request):
            raise PermissionDenied

        if request.method == "POST":
            # Populate the formset with submitted article data.
            formset = ArticleFormSet(request.POST)

            if formset.is_valid():
                articles = []

                # Convert each completed form into the dictionary
                # format expected by our story-generation service.
                for form in formset:
                    if not form.cleaned_data:
                        continue

                    data = form.cleaned_data

                    articles.append({
                        "title": data["title"],
                        "link": data["link"],
                        "publisher_id": data["publisher"].publisherid,
                        "text": data["text"],
                        "reclassify": data["reclassify"],
                        "feedback": data["bias_feedback"],
                    })

                try:
                    # Gemini generates the headline and summary.
                    # Our service saves the story, revision,
                    # articles, and relationships to PostgreSQL.
                    story = generate_and_save_story(
                        articles, created_by_user=request.user
                    )

                except Exception:
                    # Log the full error for debugging without
                    # exposing internal details in the admin page.
                    import logging
                    logging.getLogger(__name__).exception(
                        "Failed to generate story"
                    )

                    messages.error(
                        request,
                        "Story generation failed. Check the server logs."
                    )

                else:
                    # Display a success notification.
                    messages.success(
                        request,
                        f"Story {story.storyid} generated successfully!"
                    )

                    # Redirect to the newly created Story record.
                    return redirect(
                        reverse(
                            "admin:stories_story_change",
                            args=[story.pk],
                        )
                    )

        else:
            # Display two blank article forms on initial page load.
            formset = ArticleFormSet()

        # Render the page, including any validation errors.
        context = {
            **self.admin_site.each_context(request),
            "title": "Generate New Story",
            "formset": formset,
        }

        return render(
            request,
            "admin/stories/generate_story.html",
            context,
        )

    @admin.display(description="Current Revision Status")
    def current_revision_status(self, obj):
        """
        Display the review status of the story's newest revision.

        This is separate from the Story's publication status.
        A published story may have a newer revision under review.
        """

        if not obj.currentrevisionnum:
            return "No revision available"

        revision = obj.revisions.filter(
            revisionnum=obj.currentrevisionnum
        ).first()

        return revision.status if revision else "No revision available"

    def _display_revision(self, obj, number):
        if not obj.pk or not number:
            return None

        # Share one lookup across the change form's read-only fields.
        if not hasattr(obj, "_admin_display_revisions"):
            numbers = {1, obj.currentrevisionnum, obj.publishedrevisionnum} - {None}
            revisions = obj.revisions.filter(revisionnum__in=numbers).select_related(
                "created_by_user", "reviewed_by_user"
            )
            obj._admin_display_revisions = {r.revisionnum: r for r in revisions}
        return obj._admin_display_revisions.get(number)

    @staticmethod
    def _creator(revision):
        if revision and revision.created_by_user:
            return revision.created_by_user.username
        return "Unknown"

    @staticmethod
    def _reviewer(revision):
        if revision and revision.reviewed_by_user:
            return revision.reviewed_by_user.username
        if revision and revision.status == "Draft":
            return "Not reviewed"
        return "Unknown"

    @admin.display(description="Story creator")
    def story_creator(self, obj):
        return self._creator(self._display_revision(obj, 1))

    def _revision_metadata(self, revision):
        model = revision.generation_model if revision else None
        return format_html(
            "<details><summary>Revision metadata</summary>"
            "<dl><dt>Created by</dt><dd>{}</dd>"
            "<dt>Generation model</dt><dd>{}</dd>"
            "<dt>Reviewed by</dt><dd>{}</dd></dl></details>",
            self._creator(revision),
            model or "Unknown",
            self._reviewer(revision),
        )

    @admin.display(description="Attribution")
    def current_revision_metadata(self, obj):
        return self._revision_metadata(self._display_revision(obj, obj.currentrevisionnum))

    @admin.display(description="Attribution")
    def published_revision_metadata(self, obj):
        return self._revision_metadata(self._display_revision(obj, obj.publishedrevisionnum))

    @admin.display(description="Current Headline")
    def current_headline(self, obj):
        """
        Display the headline from the story's current revision.
        """
        if not obj.pk or not obj.currentrevisionnum:
            return "No revision available"

        revision = obj.revisions.filter(
            revisionnum=obj.currentrevisionnum
        ).first()

        return revision.headline if revision else "No revision available"


    @admin.display(description="Current Summary")
    def current_summary(self, obj):
        """
        Display the summary from the story's current revision.
        """
        if not obj.pk or not obj.currentrevisionnum:
            return "No revision available"

        revision = self._display_revision(obj, obj.currentrevisionnum)

        return revision.summary if revision else "No revision available"

    @staticmethod
    def _manage_article_button(article):
        return render_to_string("admin/stories/_manage_article.html", {"article": article})

    @admin.display(description="Current Source Articles")
    def current_sources(self, obj):
        """
        Display clickable links to the source articles
        associated with the current story revision.
        """

        if not obj.pk or not obj.currentrevisionnum:
            return "No revision available"

        # Retrieve articles linked to the current revision.
        links = RevisionArticle.objects.filter(
            storyid=obj,
            revisionnum=obj.currentrevisionnum,
        ).select_related("articleid", "articleid__publisherid")

        sources = []

        for link in links:
            article = link.articleid
            publisher = article.publisherid

            # Display the publisher's name alongside the title.
            publisher_name = publisher.name if publisher else "Unknown"

            sources.append((
                article.link or "",
                article.title or "Untitled article",
                publisher_name,
                article.biascategory or "Not rated",
                self._manage_article_button(article),
            ))

        if not sources:
            return "No sources available"

        # Generate a clickable link for each article.
        return format_html_join(
            "",
            '<div><a href="{}" target="_blank" rel="noopener noreferrer">{}</a> — {} - {} {}</div>',
            sources,
        )

    def has_add_permission(self, request):
        """
        Prevent administrators from manually creating Story records.

        Stories should be created through our Generate Story workflow,
        which also creates the initial revision and article links.
        """
        return False

    def has_change_permission(self, request, obj=None):
        """
        Prevent administrators from modifying archived stories.

        Archived stories remain viewable but must be restored
        before any editorial changes can be made.
        """

        # Prevent changes to individual archived stories.
        if obj is not None and obj.status == "Archived":
            return False

        # Preserve Django's normal permission checks.
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        """
        Only allow permanent deletion of eligible stories.

        Published stories must be archived before deletion.
        """

        # Preserve Django's normal deletion permission checks.
        if not super().has_delete_permission(request, obj):
            return False

        # Allow model-level permission checks for bulk actions.
        if obj is None:
            return True

        # Enforce our story lifecycle deletion rules.
        return can_delete_story(obj)

    def changeform_view(
        self, request, object_id=None, form_url="", extra_context=None
    ):
        """
        Lock existing stories during form submissions to prevent
        concurrent archiving or editorial changes.
        """

        # Viewing a story does not require a database lock.
        if request.method != "POST" or object_id is None:
            return super().changeform_view(
                request, object_id, form_url, extra_context
            )

        with transaction.atomic():

            # Lock the story before Django retrieves it and checks
            # whether the administrator has permission to modify it.
            Story.objects.select_for_update().filter(
                pk=object_id
            ).first()

            # Process the form while holding the story lock.
            return super().changeform_view(
                request, object_id, form_url, extra_context
            )

    def delete_model(self, request, obj):
        """
        Delete an individual story using our custom deletion service.
        """
        delete_story(obj.pk)

    def delete_queryset(self, request, queryset):
        """
        Delete multiple selected stories using our custom deletion service.

        If any deletion fails, roll back the entire operation.
        """
        with transaction.atomic():
            # Collect story IDs before modifying the database.
            story_ids = list(
                queryset.order_by("pk").values_list("pk", flat=True)
            )

            # Safely delete each selected story.
            for story_id in story_ids:
                delete_story(story_id)

    def generate_revision_view(self, request, story_id):
        """
        Generate a new revision of an existing story using
        the current source articles and Gemini.
        """

        # Retrieve the existing story.
        story = self.get_object(request, str(story_id))

        if story is None:
            raise Http404("Story not found")

        # Require permission to modify this story.
        if not self.has_change_permission(request, story):
            raise PermissionDenied

        if request.method == "POST":
            # Populate the forms with submitted article data.
            formset = ArticleFormSet(request.POST)

            if formset.is_valid():
                articles = []

                # Convert completed forms into the format
                # expected by our revision-generation service.
                for form in formset:
                    if not form.cleaned_data:
                        continue

                    data = form.cleaned_data

                    articles.append({
                        "title": data["title"],
                        "link": data["link"],
                        "publisher_id": data["publisher"].publisherid,
                        "text": data["text"],
                        "reclassify": data["reclassify"],
                        "feedback": data["bias_feedback"],
                    })

                try:
                    # Generate a new revision for the existing story.
                    # This preserves the previous revisions.
                    revision = generate_and_save_revision(
                        story_id,
                        articles,
                        created_by_user=request.user,
                    )

                except Exception:
                    # Record the error without exposing sensitive
                    # information to the administrator.
                    import logging
                    logging.getLogger(__name__).exception(
                        "Failed to generate revision for Story %s",
                        story_id,
                    )

                    messages.error(
                        request,
                        "Revision generation failed. Check the server logs.",
                    )

                else:
                    # Notify the administrator of the new revision.
                    messages.success(
                        request,
                        f"Revision {revision.revisionnum} "
                        f"generated successfully for Story {story_id}!",
                    )

                    # Return to the existing Story edit page.
                    return redirect(
                        reverse(
                            "admin:stories_story_change",
                            args=[story_id],
                        )
                    )

        else:
            # Display two blank article forms initially.
            formset = ArticleFormSet()

        # Render the form and display any validation errors.
        context = {
            **self.admin_site.each_context(request),
            "title": f"Generate Revision for Story {story_id}",
            "story": story,
            "formset": formset,
        }

        return render(
            request,
            "admin/stories/generate_revision.html",
            context,
        )

    def revision_history_view(self, request, story_id):
        """
        Display every generated revision for an existing story.
        """

        from django.http import Http404

        # Retrieve the story and verify it exists.
        story = self.get_object(request, str(story_id))

        if story is None:
            raise Http404("Story not found")

        # Require permission to view this story's revision history.
        if not self.has_view_or_change_permission(request, story):
            raise PermissionDenied

        # Retrieve all revisions, newest first.
        revisions = list(
            StoryRevision.objects.filter(
                storyid=story
            ).select_related(
                "created_by_user",
                "reviewed_by_user",
            ).order_by("-revisionnum")
        )

        # Retrieve article links for every revision of this story.
        links = RevisionArticle.objects.filter(
            storyid=story
        ).select_related(
            "articleid",
            "articleid__publisherid",
        )

        # Group source articles by their revision number.
        sources_by_revision = {}

        for link in links:
            sources_by_revision.setdefault(
                link.revisionnum, []
            ).append(link.articleid)

        # Attach the corresponding sources to each revision.
        # This is only for displaying the page; nothing is saved.
        for revision in revisions:
            revision.source_articles = sources_by_revision.get(
                revision.revisionnum, []
            )

        # Pass the story and its revisions to our template.
        context = {
            **self.admin_site.each_context(request),
            "title": f"Revision History for Story {story_id}",
            "story": story,
            "revisions": revisions,
        }

        return render(
            request,
            "admin/stories/revision_history.html",
            context,
        )

    @admin.action(
        permissions=["change"],
        description="Approve selected story revisions",
    )
    def approve_revision(self, request, queryset):
        """
        Approve the current Draft revision of each selected story
        using the publication service.
        """

        approved = 0
        skipped = 0

        for story in queryset:
            # Verify that the administrator can modify this story.
            if not self.has_change_permission(request, story):
                skipped += 1
                continue

            try:
                # Approve the revision using the shared service.
                approve_revision(
                    story.pk,
                    expected_revision_num=story.currentrevisionnum,
                    reviewed_by_user=request.user,
                )

                approved += 1

            except (ValueError, Story.DoesNotExist):
                # Skip stories that are no longer eligible or available.
                skipped += 1

        # Report successful approvals.
        if approved:
            self.message_user(
                request,
                f"{approved} story revision(s) approved and published.",
                messages.SUCCESS,
            )

        # Report stories that could not be approved.
        if skipped:
            self.message_user(
                request,
                f"{skipped} story revision(s) could not be approved.",
                messages.WARNING,
            )

    @admin.action(
        permissions=["change"],
        description="Archive selected stories",
    )
    def archive_selected_stories(self, request, queryset):
        """
        Archive selected published stories while preserving
        their revisions and associated metadata.
        """

        archived = 0
        skipped = 0

        for story in queryset:
            try:
                # Archive the story using the existing service.
                archive_story(story.pk)
                archived += 1

            except (ValueError, Story.DoesNotExist):
                # Skip stories that are no longer eligible or available.
                skipped += 1

        if archived:
            self.message_user(
                request,
                f"{archived} story(s) successfully archived.",
                messages.SUCCESS,
            )

        if skipped:
            self.message_user(
                request,
                f"{skipped} story(s) skipped because they could not be archived.",
                messages.WARNING,
            )

    @admin.action(
        permissions=["change"],
        description="Restore selected stories",
    )
    def restore_selected_stories(self, request, queryset):
        """
        Restore selected archived stories to their published state.
        """

        restored = 0
        skipped = 0

        for story in queryset:
            try:
                # Restore the story using the existing service.
                restore_story(story.pk)
                restored += 1

            except (ValueError, Story.DoesNotExist):
                # Skip stories that are no longer eligible or available.
                skipped += 1

        if restored:
            self.message_user(
                request,
                f"{restored} story(s) successfully restored.",
                messages.SUCCESS,
            )

        if skipped:
            self.message_user(
                request,
                f"{skipped} story(s) skipped because they could not be restored.",
                messages.WARNING,
            )

    @admin.action(
        permissions=["delete"],
        description="Delete selected stories",
    )
    def delete_selected_stories(self, request, queryset):
        """
        Permanently delete eligible selected stories while
        skipping stories that cannot be deleted.
        """

        with transaction.atomic():

            # Determine whether the administrator confirmed deletion.
            confirmed = request.POST.get("post") == "yes"

            # Lock the selected stories during confirmed deletion.
            if confirmed:
                queryset = queryset.select_for_update()

            eligible_ids = []
            skipped_stories = []

            # Evaluate stories in a consistent order.
            for story in queryset.order_by("pk"):
                if self.has_delete_permission(request, story):
                    eligible_ids.append(story.pk)
                else:
                    skipped_stories.append(story)

            # Stop if none of the selected stories can be deleted.
            if not eligible_ids:
                self.message_user(
                    request,
                    "None of the selected stories are eligible for deletion. "
                    "Published stories must be archived first.",
                    messages.WARNING,
                )
                return None

            # Pass only eligible stories to Django's deletion action.
            eligible_queryset = queryset.filter(pk__in=eligible_ids)

            response = delete_selected(
                self, request, eligible_queryset
            )

            # Add skipped stories to the confirmation page.
            if not confirmed and response is not None:
                response.context_data["skipped_stories"] = skipped_stories
                response.context_data["skipped_count"] = len(skipped_stories)
                response.context_data["eligible_count"] = len(eligible_ids)

                # Preserve the custom action for the confirmation POST.
                response.context_data["bulk_delete_action"] = (
                    "delete_selected_stories"
                )

            # Report stories skipped during confirmed deletion.
            elif confirmed and skipped_stories:
                self.message_user(
                    request,
                    f"{len(skipped_stories)} story(s) skipped because "
                    "they were not eligible for deletion.",
                    messages.WARNING,
                )

            return response

    def approve_revision_view(self, request, story_id):
        """
        Approve the current revision of a story through Django Admin.
        """

        # Only POST requests can modify the database.
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])

        # Retrieve the story and verify it exists.
        story = self.get_object(request, str(story_id))

        if story is None:
            raise Http404("Story not found")

        # Require normal Django change permissions.
        if not super().has_change_permission(request, story):
            raise PermissionDenied

        try:
            # Retrieve the revision number submitted by the browser.
            expected_revision_num = int(
                request.POST.get("expected_revision_num", "")
            )

        except (ValueError, TypeError):
            messages.error(
                request,
                "Invalid revision number. Please refresh the page."
            )

            return redirect(
                reverse("admin:stories_story_change", args=[story_id])
            )

        try:
            # Approve only the revision the administrator reviewed.
            revision = approve_revision(
                story_id,
                expected_revision_num=expected_revision_num,
                reviewed_by_user=request.user,
            )

        except Story.DoesNotExist:
            raise Http404("Story not found")

        except ValueError as error:
            # Display the reason approval was unsuccessful.
            messages.error(request, str(error))

        else:
            # Notify the administrator of successful approval.
            messages.success(
                request,
                f"Revision {revision.revisionnum} approved "
                f"for Story {story_id}!"
            )

        # Return to the Story edit page.
        return redirect(
            reverse(
                "admin:stories_story_change",
                args=[story_id],
            )
        )

    def reject_revision_view(self, request, story_id):
        """
        Display the revision rejection form and process
        submitted review feedback.
        """

        # Only GET and POST requests are supported.
        if request.method not in ("GET", "POST"):
            return HttpResponseNotAllowed(["GET", "POST"])

        # Retrieve the story and verify it exists.
        story = self.get_object(request, str(story_id))

        if story is None:
            raise Http404("Story not found")

        # Require normal Django change permissions.
        if not super().has_change_permission(request, story):
            raise PermissionDenied

        # Archived stories cannot have revisions rejected.
        if story.status == "Archived":
            messages.error(
                request,
                "Archived stories must be restored before rejecting revisions."
            )
            return redirect(
                reverse("admin:stories_story_change", args=[story_id])
            )

        # Retrieve the current revision for the rejection form.
        revision = story.revisions.filter(
            revisionnum=story.currentrevisionnum
        ).first()

        if revision is None:
            raise Http404("Current revision not found")

        # Only Draft revisions can be rejected.
        if revision.status != "Draft":
            messages.error(request, "Only Draft revisions can be rejected.")
            return redirect(
                reverse("admin:stories_story_change", args=[story_id])
            )

        # Prevent administrators from opening a rejection form
        # for a revision they have not reviewed.
        if request.method == "GET":
            try:
                expected_revision_num = int(
                    request.GET.get("expected_revision_num", "")
                )
            except (ValueError, TypeError):
                expected_revision_num = None

            if expected_revision_num != revision.revisionnum:
                messages.error(
                    request,
                    "The current revision has changed. "
                    "Please review it again."
                )
                return redirect(
                    "admin:stories_story_change",
                    story_id,
                )

        if request.method == "POST":
            form = RevisionRejectionForm(request.POST)

            # Prevent an outdated form from displaying a newer revision
            # alongside feedback intended for an older revision.
            try:
                submitted_revision = int(
                    request.POST.get("expected_revision_num", "")
                )
            except (ValueError, TypeError):
                submitted_revision = None

            if submitted_revision != revision.revisionnum:
                messages.error(
                    request,
                    "The revision has changed or the revision number "
                    "is invalid. Please review the current revision again."
                )

                return redirect(
                    reverse("admin:stories_story_change", args=[story_id])
                )

            if form.is_valid():
                try:
                    # Delegate rejection to the publication service.
                    revision = reject_revision(
                        story_id,
                        feedback=form.cleaned_data["feedback"],
                        reviewed_by_user=request.user,
                        expected_revision_num=form.cleaned_data[
                            "expected_revision_num"
                        ],
                    )

                except Story.DoesNotExist:
                    raise Http404("Story not found")

                except ValueError as error:
                    messages.error(request, str(error))

                else:
                    messages.success(
                        request,
                        f"Revision {revision.revisionnum} rejected. "
                        "Feedback saved successfully."
                    )

                return redirect(
                    reverse("admin:stories_story_change", args=[story_id])
                )

        else:
            # Record the revision being reviewed when opening the form.
            form = RevisionRejectionForm(
                initial={
                    "expected_revision_num": revision.revisionnum,
                }
            )

        # Provide the rejection template with its required context.
        context = {
            **self.admin_site.each_context(request),
            "title": f"Reject Revision for Story {story_id}",
            "story": story,
            "revision": revision,
            "form": form,
        }

        return render(
            request,
            "admin/stories/reject_revision.html",
            context,
        )

    def change_view(self, request, object_id, form_url="", extra_context=None):
        """
        Provide the current revision's status to the Story edit template.
        """
        extra_context = extra_context or {}

        story = self.get_object(request, object_id)

        if story and story.currentrevisionnum:
            revision = story.revisions.filter(
                revisionnum=story.currentrevisionnum
            ).first()

            extra_context["current_revision_status"] = (
                revision.status if revision else None
            )
            # Provide the current revision's feedback to the editable form.
            extra_context["current_review_feedback"] = (
                revision.reviewfeedback if revision else ""
            )
            # Check normal change permissions independently of archive restrictions.
            extra_context["can_manage_archive"] = (
                story is not None
                and super().has_change_permission(request, story)
            )

        return super().change_view(
            request,
            object_id,
            form_url,
            extra_context=extra_context,
        )

    def regenerate_rejected_view(self, request, story_id):
        """
        Regenerate a rejected revision using editorial feedback.

        Creates a new Draft revision without modifying the
        previously published revision.
        """

        # Regeneration changes database records, so require POST.
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])

        # Retrieve the story and verify it exists.
        story = self.get_object(request, str(story_id))

        if story is None:
            raise Http404("Story not found")

        # Require permission to modify this story.
        if not self.has_change_permission(request, story):
            raise PermissionDenied

        # Retrieve and validate the expected revision number
        # submitted by the regeneration form.
        try:
            expected_revision_num = int(
                request.POST.get("expected_revision_num", "")
            )
        except (ValueError, TypeError):
            messages.error(
                request,
                "Invalid revision number. Please refresh the page."
            )
            return redirect("admin:stories_story_change", story_id)

        try:
            # Generate a new revision using the rejected revision's
            # original articles, headline, summary, and feedback.
            revision = regenerate_rejected_revision(
                story_id,
                created_by_user=request.user,
                expected_revision_num=expected_revision_num,
            )

        except Story.DoesNotExist:
            messages.error(request, "Story not found.")

        except ValueError as error:
            # Handle invalid revision status or missing feedback.
            messages.error(request, str(error))

        except Exception:
            # Log unexpected errors for debugging without exposing
            # internal details to the administrator.
            logger.exception(
                "Failed to regenerate rejected revision for story %s",
                story_id,
            )
            messages.error(
                request,
                "Regeneration failed. Check the server logs for details.",
            )

        else:
            messages.success(
                request,
                f"Revision {revision.revisionnum} generated successfully "
                "and saved as Draft.",
            )

        # Return to the Story edit page.
        return redirect("admin:stories_story_change", story_id)

    @admin.display(description="Current Revision Review Feedback")
    def current_review_feedback(self, obj):
        """
        Display feedback associated with the current revision.
        """

        # A story without revisions cannot have review feedback.
        if not obj.currentrevisionnum:
            return "No revision available"

        # Retrieve the current revision.
        revision = self._display_revision(obj, obj.currentrevisionnum)

        # Display the feedback if it exists.
        if revision and revision.reviewfeedback:
            return revision.reviewfeedback

        return "No review feedback available"

    def archive_story_view(self, request, story_id):
        """
        Archive a published story while preserving its revisions,
        source articles, and associated metadata.
        """

        # Only POST requests can modify the database.
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])

        # Retrieve the requested story.
        story = self.get_object(request, str(story_id))

        if story is None:
            raise Http404("Story not found")

        # Require the administrator's normal change permission.
        if not super().has_change_permission(request, story):
            raise PermissionDenied

        try:
            # Archive the story using the existing service.
            archive_story(story_id)

            messages.success(
                request,
                f"Story {story_id} was successfully archived."
            )

        except ValueError as error:
            messages.error(request, str(error))

        except Story.DoesNotExist:
            raise Http404("Story not found")

        # Return to the Story page.
        return redirect(
            reverse("admin:stories_story_change", args=[story_id])
        )

    def restore_story_view(self, request, story_id):
        """
        Restore an archived story to its published state.
        """

        # Only POST requests can modify the database.
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])

        # Retrieve the requested story.
        story = self.get_object(request, str(story_id))

        if story is None:
            raise Http404("Story not found")

        # Check the underlying change permission because our
        # overridden method prevents changes to archived stories.
        if not super().has_change_permission(request, story):
            raise PermissionDenied

        try:
            # Restore the story using the existing service.
            restore_story(story_id)

            messages.success(
                request,
                f"Story {story_id} was successfully restored."
            )

        except ValueError as error:
            messages.error(request, str(error))

        except Story.DoesNotExist:
            raise Http404("Story not found")

        # Return to the Story page.
        return redirect(
            reverse("admin:stories_story_change", args=[story_id])
        )

    def save_model(self, request, obj, form, change):
        """
        Save the story and delegate review feedback updates
        to the publication service.
        """

        # Perform Django's normal model-saving behavior.
        super().save_model(request, obj, form, change)

        # Only update feedback when editing an existing story
        # and the feedback field has changed.
        if change and "review_feedback" in form.changed_data:
            update_review_feedback(
                obj.pk,
                feedback=form.cleaned_data["review_feedback"],
                expected_revision_num=form.cleaned_data["editing_revision"],
            )

    def published_headline(self, obj):
        """
        Display the headline of the currently published revision.
        """

        # A story without a published revision has nothing to display.
        if not obj.publishedrevisionnum:
            return "No published revision available"

        # Retrieve the revision currently visible to readers.
        revision = self._display_revision(obj, obj.publishedrevisionnum)

        return revision.headline if revision else "No published revision available"

    published_headline.short_description = "Published Headline"

    @admin.display(description="Published Summary")
    def published_summary(self, obj):
        """
        Display the summary of the currently published revision.
        """

        # A story without a published revision has nothing to display.
        if not obj.publishedrevisionnum:
            return "No published revision available"

        # Retrieve the revision currently visible to readers.
        revision = self._display_revision(obj, obj.publishedrevisionnum)

        return revision.summary if revision else "No published revision available"

    @admin.display(description="Published Source Articles")
    def published_sources(self, obj):
        """
        Display source articles associated with the currently
        published revision.
        """

        # A story may not have a published revision yet.
        if not obj.publishedrevisionnum:
            return "No published revision available"

        # Retrieve articles linked to the published revision.
        links = (
            RevisionArticle.objects
            .filter(
                storyid=obj,
                revisionnum=obj.publishedrevisionnum,
            )
            .select_related("articleid", "articleid__publisherid")
        )

        # Build clickable article links with their publisher names.
        articles = [
            format_html(
                '<a href="{}" target="_blank" rel="noopener noreferrer">{}</a> — {} {}',
                link.articleid.link,
                link.articleid.title,
                (
                    link.articleid.publisherid.name
                    if link.articleid.publisherid
                    else "Unknown Publisher"
                ),
                self._manage_article_button(link.articleid),
            )
            for link in links
        ]

        if not articles:
            return "No source articles found"

        return format_html_join(
            mark_safe("<br>"),
            "{}",
            ((article,) for article in articles),
        )

    def get_fieldsets(self, request, obj=None):
        """
        Display the current revision's status and the published
        revision's number in their respective fieldset headings.
        """

        # Get the existing fieldsets without modifying the originals.
        fieldsets = list(super().get_fieldsets(request, obj))

        if not obj:
            return fieldsets

        # Retrieve the current revision's status.
        current_status = None

        if obj.currentrevisionnum:
            revision = obj.revisions.filter(
                revisionnum=obj.currentrevisionnum
            ).first()

            if revision:
                current_status = revision.status

        # Update the fieldset headings.
        updated_fieldsets = []

        # Review feedback is only relevant for rejected revisions.
        show_feedback = current_status == "Rejected"

        for name, options in fieldsets:

            # Copy the fieldset options so we don't modify the
            # original fieldsets shared across Admin requests.
            options = options.copy()

            if name == "Current Revision":
                fields = list(options["fields"])

                # Determine whether the administrator can edit this story.
                can_edit = self.has_change_permission(request, obj)

                # Only display feedback for rejected revisions.
                if not show_feedback:
                    fields = [
                        field
                        for field in fields
                        if field != "review_feedback"
                    ]

                # Use the read-only display method when editing is prohibited.
                elif not can_edit:
                    fields = [
                        "current_review_feedback"
                        if field == "review_feedback"
                        else field
                        for field in fields
                    ]

                # Read-only pages do not need stale-form tracking fields.
                if not can_edit:
                    fields = [
                        field
                        for field in fields
                        if field not in (
                            "editing_revision",
                            "editing_revision_status",
                        )
                    ]

                options["fields"] = fields

            # Include the current revision's status in the heading.
            if name == "Current Revision" and current_status:
                name = f"Current Revision ({current_status})"

            elif name == "Published Revision":
                if obj.publishedrevisionnum is not None:
                    name = f"Published Revision ({obj.publishedrevisionnum})"
                else:
                    name = "Published Revision (None)"

            updated_fieldsets.append((name, options))

        return updated_fieldsets

    def get_search_results(self, request, queryset, search_term):
        """
        Search stories by their Story ID or current revision headline.

        Only search the current revision's headline, not
        headlines belonging to historical revisions.
        """

        # Return all stories when the search field is empty.
        if not search_term:
            return queryset, False

        # Find stories whose current revision headline contains
        # the entered search term.
        matching_stories = StoryRevision.objects.filter(
            revisionnum=F("storyid__currentrevisionnum"),
            headline__icontains=search_term,
        ).values("storyid_id")

        # Search by Story ID when the entered value is numeric.
        if search_term.isdigit():
            queryset = queryset.filter(
                Q(storyid=int(search_term)) |
                Q(storyid__in=matching_stories)
            )
        else:
            queryset = queryset.filter(
                storyid__in=matching_stories
            )

        return queryset, False

    def save_related(self, request, form, formsets, change):
        """
        Save the story's tag relationships after the story itself
        has been saved.

        Preserve existing relationships, add newly selected tags,
        and remove tags that were deselected.
        """

        # Allow Django Admin to save its normal related objects first.
        super().save_related(request, form, formsets, change)

        # Get the IDs of all tags selected in the form.
        selected_tag_ids = {
            tag.pk for tag in form.cleaned_data["tags"]
        }

        # Get the IDs of tags currently assigned to this story.
        existing_tag_ids = set(
            StoryTag.objects.filter(
                storyid=form.instance
            ).values_list("tagid_id", flat=True)
        )

        # Create relationships for newly selected tags.
        for tag_id in selected_tag_ids - existing_tag_ids:
            StoryTag.objects.create(
                storyid=form.instance,
                tagid_id=tag_id,
            )

        # Remove relationships for deselected tags.
        StoryTag.objects.filter(
            storyid=form.instance,
            tagid_id__in=existing_tag_ids - selected_tag_ids,
        ).delete()
    
# Customize Django Admin branding for Reel News.

# Text displayed in the top-left header.
admin.site.site_header = "Reel News Administration"

# Text displayed in the browser tab.
admin.site.site_title = "Reel News Admin"

# Heading displayed on the Admin homepage.
admin.site.index_title = "Reel News Management"

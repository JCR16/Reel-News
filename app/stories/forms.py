# Source Attribution
# Reel News team: Defines editorial forms for source articles, story generation, revisions, and tags.
# Integration: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

import json
import re
from typing import get_args
from urllib.parse import urlsplit

from django import forms
from django.conf import settings
from django.contrib.admin.widgets import AdminURLFieldWidget
from django.core.validators import URLValidator
from django.urls import reverse
from django.utils.html import format_html
from stories.models import Article, Publisher, Story, Tag
from stories.services.bias_classifier import NonPoliticalLabel, PoliticalLabel


def _normalize_publisher_name(name):
    normalized = name.casefold()
    normalized = re.sub(r"^[\W_]*the(?=$|[\W_])", "", normalized)
    return "".join(character for character in normalized if character.isalnum())


def _normalize_publisher_hostname(landingpage):
    landingpage = (landingpage or "").strip()
    if not landingpage:
        return ""

    url = landingpage
    if not url.startswith("//") and "://" not in url:
        url = f"//{url}"

    try:
        hostname = urlsplit(url).hostname or ""
    except ValueError:
        return ""

    hostname = hostname.casefold().rstrip(".")
    if hostname.startswith("www."):
        hostname = hostname[4:]
    return hostname


def _find_duplicate_publisher(field_name, value, exclude_pk):
    if field_name == "name":
        normalized_value = _normalize_publisher_name(value or "")
        normalize = _normalize_publisher_name
    else:
        normalized_value = _normalize_publisher_hostname(value)
        normalize = _normalize_publisher_hostname

    if not normalized_value:
        return None

    for publisher in Publisher.objects.all():
        if exclude_pk is not None and publisher.pk == exclude_pk:
            continue
        existing_value = getattr(publisher, field_name)
        if existing_value and normalize(existing_value) == normalized_value:
            return publisher
    return None


def _publisher_change_link(publisher):
    return format_html(
        '<a href="{}" target="_blank" rel="noopener noreferrer">'
        "View duplicate publisher</a>",
        reverse("admin:stories_publisher_change", args=(publisher.pk,)),
    )


class ArticleAdminForm(forms.ModelForm):
    positive, negative, neutral = get_args(NonPoliticalLabel)
    category_labels = {
        True: (*get_args(PoliticalLabel), "Unclear"),
        False: (positive, neutral, negative, "Unclear"),
    }
    biascategory = forms.TypedChoiceField(
        label="Bias category", required=False, empty_value=None,
        help_text=(
            "Changing the classification sets Bias source to manual, records you as "
            "the editor, and clears the AI bias score and confidence."
        ),
    )

    class Meta:
        model = Article
        labels = {
            "publisherid": "Publisher",
            "link": "Article URL",
            "ispaywalled": "Paywalled",
            "dateaccessed": "Date accessed",
            "datepublished": "Date published",
            "lastchecked": "Last checked",
            "ispolitical": "Is political",
            "biasjustification": "Bias justification",
        }
        widgets = {"link": AdminURLFieldWidget}
        exclude = ("added_by_user", "classified_by_user", "biassource", "biasconfidence", "aibiasscore")

    class Media:
        js = ("stories/js/article-classification.js",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "biascategory" not in self.fields:
            return
        field = self.fields["biascategory"]
        field.widget.attrs["data-categories"] = json.dumps(self.category_labels)
        labels = list(dict.fromkeys(self.category_labels[True] + self.category_labels[False]))
        # Keep a historical value selectable only on its own article.
        current = self.instance.biascategory
        if self.instance.pk is not None:
            # Capture the database value before bound form validation updates the instance.
            field.widget.attrs["data-saved-justification"] = self.instance.biasjustification or ""
            political = self.instance.ispolitical
            field.widget.attrs["data-saved-category"] = current or ""
            field.widget.attrs["data-saved-political"] = {
                True: "true", False: "false", None: "unknown",
            }[political]
            field.help_text = format_html(
                "<strong>Saved category:</strong> {} (Is political: {}).<br>{}",
                current or "Unclassified",
                {True: "Yes", False: "No", None: "Unknown"}[political],
                field.help_text,
            )
        if current and current not in labels:
            labels.append(current)
        field.choices = [
            ("", "Unclassified"), *((label, label) for label in labels)
        ]

    @property
    def classification_changed(self):
        return "biascategory" in self.changed_data or "ispolitical" in self.changed_data

    def clean_biasjustification(self):
        justification = self.cleaned_data["biasjustification"]
        if self.cleaned_data.get("biascategory") and self.classification_changed and justification:
            # Browsers submit textarea line breaks as CRLF.
            original = self.instance.biasjustification or ""
            if justification.splitlines() == original.strip().splitlines():
                return None
        return justification

    def clean(self):
        data = super().clean()
        category = data.get("biascategory")
        if not category or not self.classification_changed:
            return data

        political = data.get("ispolitical")
        if political is None:
            self.add_error("ispolitical", "Select Yes or No to classify this article.")
        elif category not in self.category_labels[political]:
            self.add_error("biascategory", "Choose a category compatible with the political setting.")
        return data


class ArticleInputForm(forms.Form):
    """
    Collect the information needed to generate a story
    from a single source article.
    """

    # Basic information about the article.
    title = forms.CharField(max_length=255)
    link = forms.URLField()

    # Select an existing publisher from PostgreSQL.
    publisher = forms.ModelChoiceField(
        queryset=None,
    )

    # Article content passed to Gemini (not stored permanently).
    text = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 8}),
    )
    ispaywalled = forms.NullBooleanField(label="Paywalled", required=False)

    # Allow administrators to explicitly request article reclassification
    reclassify = forms.BooleanField(
        label="Reclassify article",
        required=False,
        initial=False,
        help_text="Reevaluate the article's existing bias classification.",
    )

    # Collect optional feedback for article reclassification
    bias_feedback = forms.CharField(
        label="Classification feedback",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Optional feedback to consider when reclassifying the article.",
    )
    # Only an explicit edit can replace the stored value, including with NULL.
    paywall_edited = forms.BooleanField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Populate the publisher dropdown from our database.
        self.fields["publisher"].queryset = Publisher.objects.order_by("name")

    def generation_data(self):
        data = self.cleaned_data
        return {
            "title": data["title"],
            "link": data["link"],
            "publisher_id": data["publisher"].publisherid,
            "text": data["text"],
            "ispaywalled": data["ispaywalled"],
            "paywall_auto": not data["paywall_edited"],
            "reclassify": data["reclassify"],
            "feedback": data["bias_feedback"],
        }

# A formset lets us collect multiple articles in one submission.
ArticleFormSet = forms.formset_factory(
    ArticleInputForm,
    extra=1,
    min_num=1,
    validate_min=True,
)

class RevisionRejectionForm(forms.Form):
    """
    Collect feedback explaining why a revision was rejected.
    """

    # Track which revision the administrator intends to reject.
    expected_revision_num = forms.IntegerField(
        widget=forms.HiddenInput(),
        min_value=1,
        required=True,
    )

    feedback = forms.CharField(
        label="Reason for Rejection",
        widget=forms.Textarea(
            attrs={
                "rows": 5,
                "placeholder": (
                    "Explain what needs improvement in the "
                    "headline or summary..."
                ),
            }
        ),
        required=True,
        help_text=(
            "This feedback will be provided to Gemini "
            "when regenerating the revision."
        ),
    )


class PublisherAdminForm(forms.ModelForm):
    class Meta:
        model = Publisher
        exclude = ("location",)
        widgets = {
            "logourl": AdminURLFieldWidget,
            "landingpage": AdminURLFieldWidget,
            # Bias sources may also be plain-text citations.
            "biassource": AdminURLFieldWidget(attrs={"type": "text"}),
        }
        labels = {
            "biassource": "Bias source",
            "region": "State / Province / Region",
            "logourl": "Logo URL",
            "landingpage": "Landing page",
        }

    class Media:
        suffix = "" if settings.DEBUG else ".min"
        css = {
            "all": (
                "admin/css/vendor/select2/select2.min.css",
                "admin/css/autocomplete.css",
                "stories/css/publisher-country.css",
                "stories/css/publisher-logo.css",
            ),
        }
        js = (
            f"admin/js/vendor/jquery/jquery{suffix}.js",
            "admin/js/vendor/select2/select2.full.min.js",
            "admin/js/jquery.init.js",
            "stories/js/publisher-country.js",
            "stories/js/publisher-logo.js",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "name" in self.fields:
            self.fields["name"].required = True
        if "logourl" in self.fields and "landingpage" in self.fields:
            args = [self.instance.pk] if self.instance.pk is not None else []
            self.fields["logourl"].widget.attrs["data-logo-lookup"] = reverse(
                "admin:stories_publisher_find_logo", args=args
            )

    def clean_name(self):
        name = self.cleaned_data["name"]
        duplicate = _find_duplicate_publisher(
            "name",
            name,
            self.instance.pk,
        )
        if duplicate:
            raise forms.ValidationError(
                format_html(
                    'A publisher named "{}" already exists. {}',
                    duplicate.name,
                    _publisher_change_link(duplicate),
                )
            )
        return name

    def clean_landingpage(self):
        landingpage = self.cleaned_data["landingpage"]
        duplicate = _find_duplicate_publisher(
            "landingpage",
            landingpage,
            self.instance.pk,
        )
        if duplicate:
            raise forms.ValidationError(
                format_html(
                    'This domain is already associated with "{}". {}',
                    duplicate.name,
                    _publisher_change_link(duplicate),
                )
            )
        return landingpage


class TagAdminForm(forms.ModelForm):
    """
    Validate tag names to prevent duplicate tags.
    """

    class Meta:
        model = Tag
        fields = "__all__"

    def clean_name(self):
        # Remove leading and trailing whitespace.
        name = self.cleaned_data["name"].strip()

        # Check for existing tags with the same name,
        # ignoring capitalization.
        existing_tags = Tag.objects.filter(
            name__iexact=name
        )

        # Exclude the current tag when editing an existing one.
        if self.instance.pk:
            existing_tags = existing_tags.exclude(
                pk=self.instance.pk
            )

        if existing_tags.exists():
            raise forms.ValidationError(
                "A tag with this name already exists."
            )

        return name


class StoryAdminForm(forms.ModelForm):
    """
    Add an editable review feedback field to the Story Admin form.
    """
    attribution_fields = ("imagecredit", "imagesource", "imagesourceurl", "imagelicense")
    imagesourceurl = forms.CharField(
        label="Original image page URL", required=False,
        widget=forms.URLInput(attrs={"class": "vURLField"}),
        validators=[URLValidator(schemes=["http", "https"])],
        help_text="The HTTP(S) webpage where the image was originally published.",
    )
    confirm_attribution = forms.BooleanField(
        required=False, label="I confirm the previous attribution applies to the replacement image.",
    )

    # Track which revision was current when the form was opened.
    editing_revision = forms.IntegerField(
        widget=forms.HiddenInput(),
        required=False,
    )

    # Track the revision status when the administrator opens the form.
    editing_revision_status = forms.CharField(
        widget=forms.HiddenInput(),
        required=False,
    )

    review_feedback = forms.CharField(
        label="Current Revision Review Feedback",
        widget=forms.Textarea(attrs={"rows": 4}),
        required=False,
        help_text="Feedback used when regenerating a rejected revision.",
    )

    topics = forms.ModelMultipleChoiceField(
        queryset=Tag.objects.filter(type=Tag.Type.TOPIC).order_by("name"),
        widget=forms.SelectMultiple(attrs={"size": 5}),
        required=False,
        help_text="Hold Ctrl (or Cmd on Mac) to select multiple topics.",
    )
    tags = forms.ModelMultipleChoiceField(
        queryset=Tag.objects.filter(type=Tag.Type.TAG).order_by("name"),
        widget=forms.SelectMultiple(attrs={"size": 8}),
        required=False,
        help_text="Hold Ctrl (or Cmd on Mac) to select multiple tags.",
    )

    class Meta:
        model = Story
        fields = "__all__"
        labels = {
            "imageurl": "Image URL",
            "imagecredit": "Creator / credit",
            "imagesource": "Source / provider",
            "imagelicense": "License (optional)",
        }
        help_texts = {
            "imageurl": "Direct URL of the image file displayed with this story.",
            "imagecredit": "Name of the photographer or creator to credit, e.g. John Doe.",
            "imagesource": "Name of the agency or website that supplied the image, e.g. Unsplash.",
        }

    class Media:
        js = ("stories/js/story-image-preview.js",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if "imageurl" in self.fields:
            saved = {name: getattr(self.instance, name) or "" for name in ("imageurl", *self.attribution_fields)}
            self.fields["imageurl"].widget.attrs["data-saved-image"] = json.dumps(saved)
            if self.is_bound:
                self.data = self.data.copy()
                for name, value in saved.items():
                    self.data.setdefault(self.add_prefix(name), value)
                if saved["imageurl"] and not self.data[self.add_prefix("imageurl")].strip():
                    for name in self.attribution_fields:
                        self.data[self.add_prefix(name)] = ""

        if self.instance.pk:
            for name in ("topics", "tags"):
                if name in self.fields:
                    field = self.fields[name]
                    field.initial = field.queryset.filter(story_links__storyid=self.instance)

        # Record the revision number when opening an editable form.
        if self.instance.pk and "editing_revision" in self.fields:
            self.fields["editing_revision"].initial = (
                self.instance.currentrevisionnum
            )

        # Retrieve the current revision.
        if self.instance.pk and self.instance.currentrevisionnum:
            revision = self.instance.revisions.filter(
                revisionnum=self.instance.currentrevisionnum
            ).first()

            if revision:
                # Store the revision status for stale-form validation.
                if "editing_revision_status" in self.fields:
                    self.fields["editing_revision_status"].initial = (
                        revision.status
                    )

                # Populate editable feedback when the field is available.
                if "review_feedback" in self.fields:
                    self.fields["review_feedback"].initial = (
                        revision.reviewfeedback or ""
                    )

                    # Only rejected revisions can have editable feedback.
                    if revision.status != "Rejected":
                        self.fields["review_feedback"].disabled = True

    def clean(self):
        """
        Prevent saving an outdated Story form if another administrator
        has created a newer revision since the page was opened.
        """

        # Run Django's normal form validation first.
        cleaned_data = super().clean()

        image = cleaned_data.get("imageurl")
        if image and self.instance.imageurl and image != self.instance.imageurl:
            previous = [getattr(self.instance, name) or "" for name in self.attribution_fields]
            submitted = [cleaned_data.get(name) or "" for name in self.attribution_fields]
            if any(previous) and previous == submitted and not cleaned_data.get("confirm_attribution"):
                self.add_error("confirm_attribution", "Image URL changed. Update or clear the previous attribution, or confirm it still applies.")
        if "imageurl" in cleaned_data and not image and self.instance.imageurl:
            for name in self.attribution_fields:
                cleaned_data[name] = None

        # Only check existing stories.
        if not self.instance.pk:
            return cleaned_data

        # Revision number submitted by the browser.
        editing_revision = cleaned_data.get("editing_revision")

        # Retrieve the latest revision number directly from the database.
        current_revision = (
            Story.objects
            .values_list("currentrevisionnum", flat=True)
            .get(pk=self.instance.pk)
        )

        # Reject forms that were opened before a newer revision existed.
        if editing_revision != current_revision:
            raise forms.ValidationError(
                "This story has been updated since you opened this page. "
                "Please refresh the page before saving your changes."
            )

        # Retrieve the current revision's latest status.
        revision = self.instance.revisions.filter(
            revisionnum=current_revision
        ).first()

        # Prevent saving if the revision status has changed.
        if (
            revision is None
            or cleaned_data.get("editing_revision_status") != revision.status
        ):
            raise forms.ValidationError(
                "This story has been updated since you opened this page. "
                "Please refresh the page before saving your changes."
            )

        # Validate feedback eligibility before saving the story.
        if "review_feedback" in self.changed_data:

            # Retrieve the revision associated with the submitted form.
            revision = self.instance.revisions.filter(
                revisionnum=editing_revision
            ).first()

            # Only rejected revisions can have their feedback modified.
            if revision is None or revision.status != "Rejected":
                raise forms.ValidationError(
                    "Review feedback can only be updated "
                    "on Rejected revisions."
                )

        return cleaned_data

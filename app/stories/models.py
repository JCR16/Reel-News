# Source Attribution
# Reel News team: Maps the Reel News story, revision, source article, publisher, and tag schema.
# Integration: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django_countries import countries

class Story(models.Model):
    storyid = models.AutoField(
        db_column="storyID",
        primary_key=True,
    )
    currentrevisionnum = models.IntegerField(
        db_column="currentRevisionNum",
        blank=True,
        null=True,
    )
    publishedrevisionnum = models.IntegerField(
        db_column="publishedRevisionNum",
        blank=True,
        null=True
    )
    datecreated = models.DateTimeField(
        db_column="dateCreated",
        blank=True,
        null=True,
    )
    datemodified = models.DateTimeField(
        db_column="dateModified",
        blank=True,
        null=True,
    )
    status = models.CharField(
        max_length=30,
        blank=True,
        null=True
    )
    imageurl = models.URLField(
        db_column="imageURL",
        max_length=2048,
        blank=True,
        null=True
    )

    # Credit line for the image creator or rights holder.
    imagecredit = models.CharField(max_length=255, db_column="imageCredit", blank=True, null=True)
    # Name of the provider that supplied the story image.
    imagesource = models.CharField(max_length=100, db_column="imageSource", blank=True, null=True)
    # Original webpage hosting the image. The direct asset URL belongs in imageurl.
    imagesourceurl = models.TextField(db_column="imageSourceURL", blank=True, null=True)
    # License under which the image is used.
    imagelicense = models.CharField(max_length=100, db_column="imageLicense", blank=True, null=True)

    def __str__(self):
        """
        Display the story's ID and current revision headline.
        """

        if self.pk and self.currentrevisionnum is not None:
            revision = self.revisions.filter(
                revisionnum=self.currentrevisionnum
            ).first()

            if revision and revision.headline:
                return f"Story {self.pk}: {revision.headline}"

        # Fall back to the Story ID if no headline is available.
        return f"Story {self.pk}"

    class Meta:
        managed = False
        db_table = "story"



class StoryRevision(models.Model):
    pk = models.CompositePrimaryKey("storyid", "revisionnum")

    storyid = models.ForeignKey(
    Story,
    models.DO_NOTHING,
    db_column="storyID",
    related_name="revisions",
)
    revisionnum = models.IntegerField(db_column="revisionNum")
    datecreated = models.DateTimeField(
        db_column="dateCreated",
        blank=True,
        null=True,
    )
    created_by_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        db_column="createdByUserID",
        related_name="created_story_revisions",
        blank=True,
        null=True,
    )
    generation_model = models.TextField(
        db_column="generationModel",
        blank=True,
        null=True,
    )
    reviewed_by_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        db_column="reviewedByUserID",
        related_name="reviewed_story_revisions",
        blank=True,
        null=True,
    )
    headline = models.CharField(max_length=255, blank=True, null=True)
    summary = models.TextField(blank=True, null=True)
    changenote = models.TextField(
        db_column="changeNote",
        blank=True,
        null=True,
    )
    status = models.CharField(
        max_length=20,
        default="Draft"
    )
    reviewfeedback = models.TextField(
        db_column="reviewFeedback",
        blank=True,
        null=True
    )

    class Meta:
        managed = False
        db_table = "story_revision"



class Publisher(models.Model):
    publisherid = models.AutoField(
        db_column="publisherID",
        primary_key=True,
    )
    name = models.CharField(max_length=255, blank=True, null=True)
    location = models.CharField(max_length=255, blank=True, null=True)
    city = models.CharField(max_length=100, blank=True, null=True)
    region = models.CharField(max_length=100, blank=True, null=True)
    country = models.CharField(max_length=2, choices=countries, blank=True, null=True)
    logourl = models.TextField(
        db_column="logoURL",
        blank=True,
        null=True,
    )
    landingpage = models.TextField(
        db_column="landingPage",
        blank=True,
        null=True,
    )
    biascategory = models.CharField(
        db_column="biasCategory",
        max_length=20,
        blank=True,
        null=True,
    )
    biassource = models.TextField(
        db_column="biasSource",
        blank=True,
        null=True,
    )

    def clean(self):
        super().clean()
        if not self.country and any((part or "").strip() for part in (self.city, self.region)):
            raise ValidationError({"country": "Select a country when entering a city or region."})

    @property
    def formatted_location(self):
        if not self.country:
            return ""
        city = (self.city or "").strip()
        region = (self.region or "").strip()
        if self.country == "US":
            place = "Washington, D.C." if region == "District of Columbia" else region or city
            country = "USA"
        else:
            place = city or region
            country = "UK" if self.country == "GB" else self.get_country_display()
        return f"{place}, {country}" if place else country

    def __str__(self):
        # Display the publisher's name instead of "Publisher object (ID)".
        return self.name or f"Publisher {self.publisherid}"

    class Meta:
        managed = False
        db_table = "publisher"



class Article(models.Model):
    articleid = models.AutoField(
        db_column="articleID",
        primary_key=True,
    )
    added_by_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        db_column="addedByUserID",
        related_name="added_articles",
        blank=True,
        null=True,
    )
    classified_by_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        db_column="classifiedByUserID",
        related_name="classified_articles",
        blank=True,
        null=True,
    )
    title = models.CharField(max_length=255, blank=True, null=True)
    link = models.TextField(blank=True, null=True)
    dateaccessed = models.DateTimeField(
        db_column="dateAccessed",
        blank=True,
        null=True,
    )
    datepublished = models.DateTimeField(
        db_column="datePublished",
        blank=True,
        null=True,
    )
    lastchecked = models.DateTimeField(
        db_column="lastChecked",
        blank=True,
        null=True,
    )
    # True = paywalled, False = not paywalled, None = unknown.
    ispaywalled = models.BooleanField(
        db_column="isPaywalled",
        blank=True,
        null=True,
    )
    hash = models.CharField(max_length=64, blank=True, null=True)
    publisherid = models.ForeignKey(
        Publisher,
        models.PROTECT,
        db_column="publisherID",
        related_name="articles",
        blank=True,
        null=True,
    )
    biascategory = models.CharField(
        db_column="biasCategory",
        max_length=20,
        blank=True,
        null=True,
    )
    biassource = models.TextField(
        db_column="biasSource",
        blank=True,
        null=True,
    )
    aibiasscore = models.FloatField(
        db_column="aiBiasScore",
        blank=True,
        null=True,
    )

    # Confidence in the assigned article framing classification (0.0-1.0).
    biasconfidence = models.FloatField(
        db_column="biasConfidence",
        blank=True,
        null=True,
    )

    # Indicates whether the article contains political subject matter.
    ispolitical = models.BooleanField(
        db_column="isPolitical",
        blank=True,
        null=True,
    )

    # Explanation of the assigned article framing classification.
    biasjustification = models.TextField(
        db_column="biasJustification",
        blank=True,
        null=True,
    )

    class Meta:
        managed = False
        db_table = "article"

        

class RevisionArticle(models.Model):
    pk = models.CompositePrimaryKey(
        "articleid", "storyid", "revisionnum"
    )

    articleid = models.ForeignKey(
        Article,
        models.DO_NOTHING,
        db_column="articleID",
        related_name="revision_links",
    )
    storyid = models.ForeignKey(
        Story,
        models.DO_NOTHING,
        db_column="storyID",
    )
    revisionnum = models.IntegerField(
        db_column="revisionNum",
    )

    class Meta:
        managed = False
        db_table = "revision_article"



class ArticleText(models.Model):
    articleid = models.OneToOneField(
        Article,
        models.CASCADE,
        db_column="articleID",
        primary_key=True
    )
    text = models.TextField()

    class Meta:
        managed = False
        db_table = "article_text"

class Tag(models.Model):
    """
    Represents a category or topic that can be assigned to stories.

    Examples: Politics, Technology, World News.
    """

    # Both kinds share the existing story_tag relationship.
    class Type(models.TextChoices):
        TOPIC = "topic", "Topic"
        TAG = "tag", "Tag"

    type = models.CharField(max_length=10, choices=Type.choices, default=Type.TAG)

    # PostgreSQL automatically generates unique tag IDs.
    tagid = models.AutoField(
        db_column="tagID",
        primary_key=True,
    )

    name = models.CharField(
        max_length=255,
        blank=True,
        null=True,
    )

    description = models.TextField(
        blank=True,
        null=True,
    )

    def __str__(self):
        # Display the tag name in Django Admin.
        return self.name or f"Tag {self.tagid}"

    class Meta:
        managed = False
        db_table = "tag"

class StoryTag(models.Model):
    """
    Junction table connecting stories and tags.

    A story can have multiple tags, and the same tag
    can be assigned to multiple stories.
    """

    # Prevent duplicate story/tag combinations.
    pk = models.CompositePrimaryKey("storyid", "tagid")

    storyid = models.ForeignKey(
        Story,
        models.DO_NOTHING,
        db_column="storyID",
        related_name="tag_links",
    )

    tagid = models.ForeignKey(
        Tag,
        models.DO_NOTHING,
        db_column="tagID",
        related_name="story_links",
    )

    class Meta:
        managed = False
        db_table = "story_tag"



class Author(models.Model):
    """
    Represents an author of one or more source articles.
    """

    authorid = models.AutoField(
        db_column="authorID",
        primary_key=True,
    )

    firstname = models.CharField(
        db_column="firstName",
        max_length=255,
        blank=True,
        null=True,
    )

    lastname = models.CharField(
        db_column="lastName",
        max_length=255,
        blank=True,
        null=True,
    )

    def __str__(self):
        # Display the author's full name when available.
        name = f"{self.firstname or ''} {self.lastname or ''}".strip()
        return name or f"Author {self.authorid}"

    class Meta:
        managed = False
        db_table = "author"


class ArticleAuthor(models.Model):
    """
    Junction table connecting articles to their authors.

    An article can have multiple authors, and an author
    can contribute to multiple articles.
    """

    pk = models.CompositePrimaryKey("articleid", "authorid")

    articleid = models.ForeignKey(
        Article,
        models.DO_NOTHING,
        db_column="articleID",
        related_name="author_links",
    )

    authorid = models.ForeignKey(
        Author,
        models.DO_NOTHING,
        db_column="authorID",
        related_name="article_links",
    )

    class Meta:
        managed = False
        db_table = "article_author"


class ArticleTag(models.Model):
    """
    Junction table connecting articles to tags.

    Reserved for future functionality, such as automated
    article categorization and clustering.
    """

    pk = models.CompositePrimaryKey("articleid", "tagid")

    articleid = models.ForeignKey(
        Article,
        models.DO_NOTHING,
        db_column="articleID",
        related_name="tag_links",
    )

    tagid = models.ForeignKey(
        Tag,
        models.DO_NOTHING,
        db_column="tagID",
        related_name="article_links",
    )

    class Meta:
        managed = False
        db_table = "article_tag"

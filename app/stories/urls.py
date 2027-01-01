# Source Attribution
# Reel News team: Maps story detail, public history, and specific revision routes.
# Integration: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

from django.urls import path
from . import views


from django.urls import path
from . import views

urlpatterns = [
    path("collections/<int:collection_id>/", views.saved_collection, name="saved_collection"),
    # Display the latest published revision.
    path(
        "<int:story_id>/",
        views.story_detail,
        name="story_detail",
    ),

    # Display the story's published revision history.
    path(
        "<int:story_id>/history/",
        views.story_history,
        name="story_history",
    ),

    # Display a specific published revision.
    path(
        "<int:story_id>/revision/<int:revision_num>/",
        views.story_detail,
        name="story_revision",
    ),
]

"""
urlpatterns = [
    path("", views.feed, name="feed"),
    path("story/<int:story_id>/", views.story_detail, name="story_detail"),
    path("story/<int:story_id>/sources/", views.story_sources, name="story_sources"),
    path("feed/load-more/", views.load_more, name="load_more"),
]
"""
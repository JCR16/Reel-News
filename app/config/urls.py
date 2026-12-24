# Source Attribution
# Reel News team: Adds the feed, story, health check, and account routes to the scaffold's admin routing.
# External code: Django startproject scaffold (BSD-3-Clause), https://github.com/django/django/tree/main/django/conf/project_template
# License: https://github.com/django/django/blob/main/LICENSE
# The current route descriptions above supersede the historical API paths below.

"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import include, path
from . import views
from .views import health_check
from stories import views as story_views
from django.contrib.auth import views as auth_views


handler404 = story_views.public_page_not_found

urlpatterns = [
    path("", story_views.feed, name="feed"),
    path("stories/", include("stories.urls")),
    path("admin/", admin.site.urls),
    path("health/", health_check),

    path("accounts/", include("accounts.urls")),
]

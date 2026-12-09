# Source Attribution
# Reel News team: Provides the application's health check response.
# Integration: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

from django.http import JsonResponse


def health_check(request):
    return JsonResponse({
        "status": "ok"
    })

# Source Attribution
# Project role: Django WSGI entry point.
# External code: Django startproject scaffold (BSD-3-Clause), https://github.com/django/django/tree/main/django/conf/project_template
# License: https://github.com/django/django/blob/main/LICENSE

"""
WSGI config for config project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/6.1/howto/deployment/wsgi/
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

application = get_wsgi_application()

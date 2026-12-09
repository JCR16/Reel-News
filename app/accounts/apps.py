# Source Attribution
# Reel News team: Registers the accounts application.
# Framework boilerplate: Matches Django startapp's AppConfig scaffold (BSD-3-Clause), https://github.com/django/django/tree/main/django/conf/app_template

from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = 'accounts'

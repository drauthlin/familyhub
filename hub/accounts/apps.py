from django.apps import AppConfig
from django.contrib.admin import apps as admin_apps


class AccountsConfig(AppConfig):
    name = "hub.accounts"
    default = True
    default_auto_field = "django.db.models.BigAutoField"


class HubAdminConfig(admin_apps.AdminConfig):
    default = False
    default_site = "hub.accounts.admin_site.VerifiedAdminSite"

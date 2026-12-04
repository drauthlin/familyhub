from django.contrib import admin

from hub.audit.models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    """Read-only: parents can look, nobody can add, change or delete."""

    list_display = ["occurred_at", "actor_label", "action", "summary", "source", "client_ip"]
    list_filter = ["action", "source"]
    search_fields = ["summary", "actor_label", "action"]
    date_hierarchy = "occurred_at"
    readonly_fields = [f.name for f in AuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

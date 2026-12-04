from django.contrib import admin

from hub import audit
from hub.kiosk.models import KioskDevice


@admin.register(KioskDevice)
class KioskDeviceAdmin(admin.ModelAdmin):
    list_display = ["name", "is_active", "enrolled_by", "created_at", "last_seen_at"]
    list_filter = ["is_active"]
    readonly_fields = ["enrolled_by", "created_at", "last_seen_at"]

    def has_add_permission(self, request):
        return False  # enroll from the screen itself at /kiosk/enroll

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if "is_active" in form.changed_data:
            verb = "Re-activated" if obj.is_active else "Revoked"
            audit.record(
                "kiosk.reactivate" if obj.is_active else "kiosk.revoke",
                f'{verb} screen "{obj.name}"',
                source="admin",
                target=obj,
                request=request,
            )
        elif form.changed_data:
            audit.record(
                "kiosk.update",
                f'Renamed screen to "{obj.name}"',
                source="admin",
                target=obj,
                metadata={"fields": form.changed_data},
                request=request,
            )

    def delete_model(self, request, obj):
        audit.record(
            "kiosk.delete",
            f'Deleted screen "{obj.name}"',
            source="admin",
            target=obj,
            request=request,
        )
        super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        for obj in queryset:
            audit.record(
                "kiosk.delete",
                f'Deleted screen "{obj.name}"',
                source="admin",
                target=obj,
                request=request,
            )
        super().delete_queryset(request, queryset)

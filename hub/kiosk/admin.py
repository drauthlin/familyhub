from django.contrib import admin

from hub.kiosk.models import KioskDevice


@admin.register(KioskDevice)
class KioskDeviceAdmin(admin.ModelAdmin):
    list_display = ["name", "is_active", "enrolled_by", "created_at", "last_seen_at"]
    list_filter = ["is_active"]
    readonly_fields = ["enrolled_by", "created_at", "last_seen_at"]

    def has_add_permission(self, request):
        return False  # enroll from the screen itself at /kiosk/enroll

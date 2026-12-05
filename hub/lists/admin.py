from django.contrib import admin

from hub.lists.models import Note


@admin.register(Note)
class NoteAdmin(admin.ModelAdmin):
    list_display = ("text", "author", "pinned", "expires_on", "created_at")
    list_filter = ("pinned", "author")
    search_fields = ("text",)

from django import forms
from django.contrib import admin

from hub.audit import record
from hub.chores.models import WEEKDAY_NAMES, Chore, ChoreCompletion, weekdays_mask


class ChoreForm(forms.ModelForm):
    days = forms.TypedMultipleChoiceField(
        choices=list(enumerate(WEEKDAY_NAMES)),
        coerce=int,
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Weekdays",
        help_text="For weekly chores.",
    )

    class Meta:
        model = Chore
        fields = [
            "title",
            "description",
            "icon",
            "points",
            "assignees",
            "rotation",
            "recurrence",
            "due_time",
            "starts_on",
            "ends_on",
            "requires_approval",
            "is_active",
            "created_by",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        mask = self.instance.weekdays or 0
        self.initial["days"] = [i for i in range(7) if mask & (1 << i)]

    def clean(self):
        cleaned = super().clean()
        self.instance.weekdays = weekdays_mask(cleaned.get("days") or [])
        return cleaned


@admin.register(Chore)
class ChoreAdmin(admin.ModelAdmin):
    form = ChoreForm
    list_display = ("__str__", "points", "recurrence", "rotation", "is_active")
    list_filter = ("recurrence", "is_active", "assignees")
    filter_horizontal = ("assignees",)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        record(
            "chore.update" if change else "chore.create",
            f"{'Changed' if change else 'Created'} chore {obj.title}",
            source="admin",
            target=obj,
            metadata={"fields": sorted(form.changed_data)},
            request=request,
        )

    def delete_model(self, request, obj):
        record(
            "chore.delete",
            f"Deleted chore {obj.title}",
            source="admin",
            target=obj,
            request=request,
        )
        super().delete_model(request, obj)


@admin.register(ChoreCompletion)
class ChoreCompletionAdmin(admin.ModelAdmin):
    list_display = ("chore", "profile", "occurrence_date", "status", "marked_done_at")
    list_filter = ("status", "profile")
    readonly_fields = ("marked_done_at", "reviewed_by", "reviewed_at")

    def has_add_permission(self, request):
        return False

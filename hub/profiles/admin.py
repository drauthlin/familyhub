from django import forms
from django.contrib import admin

from hub import audit
from hub.profiles.models import PIN_RE, Profile


class ProfileForm(forms.ModelForm):
    new_pin = forms.RegexField(
        regex=PIN_RE,
        required=False,
        label="New PIN",
        help_text="4 digits. Leave blank to keep the current PIN.",
        widget=forms.PasswordInput(render_value=False, attrs={"inputmode": "numeric"}),
        error_messages={"invalid": "A PIN is exactly 4 digits."},
    )

    class Meta:
        model = Profile
        fields = [
            "display_name",
            "slug",
            "role",
            "is_admin",
            "color",
            "avatar",
            "calendar_entity",
            "sort_order",
            "is_active",
            "user",
        ]

    def save(self, commit=True):
        profile = super().save(commit=False)
        if self.cleaned_data.get("new_pin"):
            profile.set_pin(self.cleaned_data["new_pin"])
        if commit:
            profile.save()
        return profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    form = ProfileForm
    list_display = ["display_name", "role", "color", "avatar", "has_pin", "locked_until"]
    readonly_fields = ["failed_pin_attempts", "locked_until"]
    prepopulated_fields = {"slug": ["display_name"]}
    actions = ["clear_lockout"]

    @admin.display(boolean=True, description="PIN set")
    def has_pin(self, obj):
        return obj.has_pin

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        changed = [f for f in form.changed_data if f != "new_pin"]
        pin_changed = bool(form.cleaned_data.get("new_pin"))
        parts = []
        if changed:
            parts.append("changed " + ", ".join(changed))
        if pin_changed:
            parts.append("set a new PIN")
        if change and not parts:
            return
        audit.record(
            "profile.update" if change else "profile.create",
            f"{'Updated' if change else 'Created'} profile {obj}"
            + (f": {'; '.join(parts)}" if parts and change else ""),
            source="admin",
            target=obj,
            # Field names only, never values: a PIN or other secret can't leak here.
            metadata={"fields": changed, "pin_changed": pin_changed},
            request=request,
        )

    def delete_model(self, request, obj):
        audit.record(
            "profile.delete", f"Deleted profile {obj}", source="admin", target=obj, request=request
        )
        super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        for obj in queryset:
            audit.record(
                "profile.delete",
                f"Deleted profile {obj}",
                source="admin",
                target=obj,
                request=request,
            )
        super().delete_queryset(request, queryset)

    @admin.action(description="Clear PIN lockout")
    def clear_lockout(self, request, queryset):
        for profile in queryset:
            audit.record(
                "pin.lockout_cleared",
                f"Cleared PIN lockout for {profile}",
                source="admin",
                target=profile,
                request=request,
            )
        queryset.update(failed_pin_attempts=0, locked_until=None)

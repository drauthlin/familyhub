from django import forms
from django.contrib import admin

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

    @admin.action(description="Clear PIN lockout")
    def clear_lockout(self, request, queryset):
        queryset.update(failed_pin_attempts=0, locked_until=None)

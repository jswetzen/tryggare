from django.contrib import admin

from .models import InvitationConsent


@admin.register(InvitationConsent)
class InvitationConsentAdmin(admin.ModelAdmin):
    """Proof, so it cannot be added or changed by hand. It can be deleted."""

    list_display = ["email", "name", "source", "event_name", "consented_at"]
    search_fields = ["email", "name"]
    fields = [
        "email",
        "name",
        "source",
        "event_name",
        "wording",
        "consented_at",
        "confirmed_at",
    ]
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

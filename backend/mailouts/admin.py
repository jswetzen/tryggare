from django.contrib import admin

from . import invitations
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

    def delete_model(self, request, obj):
        """Whoever signed up on the website has no family, so this is how they
        are erased: also from invitations that wait or have been sent."""
        invitations.forget([obj.email])

    def delete_queryset(self, request, queryset):
        invitations.forget(list(queryset.values_list("email", flat=True)))

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

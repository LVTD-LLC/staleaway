from django.contrib import admin, messages

from core import waitlist
from core.models import (
    ApiToken,
    BlogPost,
    EmailPreference,
    EmailSent,
    Finding,
    FreshnessScan,
    Page,
    Profile,
    Sitemap,
    WaitlistEntry,
)


@admin.register(WaitlistEntry)
class WaitlistEntryAdmin(admin.ModelAdmin):
    list_display = ("email", "name", "website", "status", "created_at", "invited_at", "accepted_at")
    list_filter = ("status", "created_at")
    search_fields = ("email", "name", "website", "note")
    readonly_fields = ("invite_token", "invited_at", "accepted_at", "user", "created_at")
    actions = ["send_invitations"]

    @admin.action(description="Send invitation email")
    def send_invitations(self, request, queryset):
        sent = sum(1 for entry in queryset if waitlist.send_invite(entry))
        skipped = queryset.count() - sent
        self.message_user(request, f"Sent {sent} invitation(s).", messages.SUCCESS)
        if skipped:
            self.message_user(
                request, f"Skipped {skipped} (already joined or delivery failed).", messages.WARNING
            )


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "is_grandfathered",
        "subscription_status",
        "trial_ends_at",
        "subscription_current_period_end",
        "created_at",
    )
    list_filter = ("is_grandfathered", "subscription_status")
    search_fields = ("user__email", "user__username", "stripe_customer_id")
    raw_id_fields = ("user",)
    readonly_fields = ("key", "stripe_customer_id", "stripe_subscription_id")


@admin.register(BlogPost)
class BlogPostAdmin(admin.ModelAdmin):
    list_display = ("title", "slug", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("title", "slug", "content")


@admin.register(Sitemap)
class SitemapAdmin(admin.ModelAdmin):
    list_display = (
        "sitemap_url",
        "profile",
        "pages_per_review",
        "review_cadence",
        "is_active",
        "created_at",
    )
    list_filter = ("review_cadence", "is_active", "created_at")
    search_fields = ("sitemap_url", "profile__user__email")
    list_editable = ("is_active",)


@admin.register(Page)
class PageAdmin(admin.ModelAdmin):
    list_display = (
        "url",
        "profile",
        "sitemap",
        "is_active",
        "needs_review",
        "reviewed",
        "reviewed_at",
        "created_at",
    )
    list_filter = ("is_active", "needs_review", "reviewed", "created_at")
    search_fields = ("url", "profile__user__email")
    list_editable = ("is_active", "needs_review")


@admin.register(EmailSent)
class EmailSentAdmin(admin.ModelAdmin):
    list_display = ("profile", "created_at")
    list_filter = ("created_at",)
    search_fields = ("profile__user__email",)


@admin.register(EmailPreference)
class EmailPreferenceAdmin(admin.ModelAdmin):
    list_display = ("email_address", "profile", "enabled", "created_at")
    list_filter = ("enabled", "created_at")
    search_fields = ("email_address", "profile__user__email")
    list_editable = ("enabled",)


@admin.register(ApiToken)
class ApiTokenAdmin(admin.ModelAdmin):
    list_display = ("name", "profile", "prefix", "last_used_at", "revoked_at", "created_at")
    search_fields = ("name", "profile__user__email", "prefix")
    readonly_fields = ("profile", "token_hash", "prefix", "last_used_at", "created_at")


@admin.register(FreshnessScan)
class FreshnessScanAdmin(admin.ModelAdmin):
    list_display = (
        "id", "sitemap", "status", "trigger", "pages_checked", "pages_failed",
        "findings_new", "created_at", "finished_at",
    )  # fmt: skip
    list_filter = ("status", "trigger")
    raw_id_fields = ("profile", "sitemap")
    readonly_fields = ("page_ids",)


@admin.register(Finding)
class FindingAdmin(admin.ModelAdmin):
    list_display = ("title", "page", "kind", "severity", "status", "created_at")
    list_filter = ("status", "kind", "severity")
    search_fields = ("title", "original_text", "page__url")
    raw_id_fields = ("profile", "sitemap", "page", "scan")

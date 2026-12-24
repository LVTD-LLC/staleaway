from django.contrib.auth.models import User
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django_q.tasks import async_task

from core.base_models import BaseModel
from core.choices import (
    AccessLevel,
    BlogPostStatus,
    FindingKind,
    FindingSeverity,
    FindingStatus,
    ProfileStates,
    ReviewCadence,
    ReviewOutcome,
    ScanStatus,
    ScanTrigger,
    SitemapImportStatus,
    WaitlistStatus,
)
from core.model_utils import (
    generate_invite_token,
    generate_oauth_client_id,
    generate_random_key,
)
from staleaway.utils import get_staleaway_logger

logger = get_staleaway_logger(__name__)


class Profile(BaseModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    key = models.CharField(max_length=30, unique=True, default=generate_random_key)
    experimental_flag = models.BooleanField(default=False)

    # Accounts created before paid plans keep Pro for free. Never cleared by billing code.
    is_grandfathered = models.BooleanField(
        default=False,
        help_text="Founding account: full access without a subscription",
    )
    trial_ends_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="End of the free trial that starts when an invitation is accepted",
    )
    trial_ending_notice_sent_at = models.DateTimeField(null=True, blank=True)
    trial_ended_notice_sent_at = models.DateTimeField(null=True, blank=True)
    subscription_status = models.CharField(
        max_length=32,
        blank=True,
        default="",
        help_text="Latest Stripe subscription status, e.g. active, trialing, past_due, canceled",
    )
    subscription_current_period_end = models.DateTimeField(null=True, blank=True)
    subscription_cancel_at_period_end = models.BooleanField(default=False)

    stripe_subscription_id = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="The user's Stripe subscription id, if it exists",
    )
    stripe_customer_id = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="The user's Stripe customer id, if it exists",
    )
    stripe_plan_key = models.CharField(
        max_length=64,
        blank=True,
        default="",
        help_text="Current normalized billing plan key derived from Stripe",
    )

    state = models.CharField(
        max_length=255,
        choices=ProfileStates.choices,
        default=ProfileStates.STRANGER,
        help_text="The current state of the user's profile",
    )

    preferred_email_time = models.TimeField(
        null=True,
        blank=True,
        help_text="Preferred time of day to receive emails (in user's timezone)",
    )
    timezone = models.CharField(
        max_length=63,
        default="UTC",
        help_text="User's timezone (e.g., 'America/New_York', 'Europe/London')",
    )

    # Stripe keeps `past_due` while it retries a failed renewal; access continues meanwhile.
    PAID_STATUSES = frozenset({"active", "trialing", "past_due"})

    @property
    def has_active_subscription(self) -> bool:
        return self.subscription_status in self.PAID_STATUSES

    @property
    def trial_active(self) -> bool:
        return bool(self.trial_ends_at and self.trial_ends_at > timezone.now())

    @property
    def trial_days_left(self) -> int:
        if not self.trial_active:
            return 0
        seconds = (self.trial_ends_at - timezone.now()).total_seconds()
        return max(1, -(-int(seconds) // 86400))

    @property
    def access_level(self) -> str:
        if self.is_grandfathered:
            return AccessLevel.GRANDFATHERED
        if self.has_active_subscription:
            return AccessLevel.SUBSCRIBED
        if self.trial_active:
            return AccessLevel.TRIAL
        return AccessLevel.EXPIRED

    @property
    def has_access(self) -> bool:
        return self.access_level != AccessLevel.EXPIRED

    def track_state_change(self, to_state, metadata=None, source=None):
        async_task(
            "core.tasks.track_state_change",
            profile_id=self.id,
            from_state=self.current_state,
            to_state=to_state,
            metadata=metadata,
            source_function=source,
            group="Track State Change",
        )

    @property
    def current_state(self):
        if not self.state_transitions.all().exists():
            return ProfileStates.STRANGER
        latest_transition = self.state_transitions.latest("created_at")
        return latest_transition.to_state



class ProfileStateTransition(BaseModel):
    profile = models.ForeignKey(
        Profile,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="state_transitions",
    )
    from_state = models.CharField(max_length=255, choices=ProfileStates.choices)
    to_state = models.CharField(max_length=255, choices=ProfileStates.choices)
    backup_profile_id = models.IntegerField()
    metadata = models.JSONField(null=True, blank=True)


class BlogPost(BaseModel):
    title = models.CharField(max_length=250)
    description = models.TextField(blank=True)
    slug = models.SlugField(max_length=250)
    tags = models.TextField()
    content = models.TextField()
    icon = models.ImageField(upload_to="blog_post_icons/", blank=True)
    image = models.ImageField(upload_to="blog_post_images/", blank=True)
    status = models.CharField(
        max_length=10,
        choices=BlogPostStatus.choices,
        default=BlogPostStatus.DRAFT,
    )

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("blog_post", kwargs={"slug": self.slug})


class Feedback(BaseModel):
    profile = models.ForeignKey(
        Profile,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="feedback",
        help_text="The user who submitted the feedback",
    )
    feedback = models.TextField(
        help_text="The feedback text",
    )
    page = models.CharField(
        max_length=255,
        help_text="The page where the feedback was submitted",
    )

    def __str__(self):
        return f"{self.profile.user.email}: {self.feedback}"

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        super().save(*args, **kwargs)

        if is_new:
            from django.conf import settings
            from django.core.mail import send_mail

            subject = "New Feedback Submitted"
            message = f"""
                New feedback was submitted:\n\n
                User: {self.profile.user.email if self.profile else "Anonymous"}
                Feedback: {self.feedback}
                Page: {self.page}
            """
            from_email = settings.DEFAULT_FROM_EMAIL
            recipient_list = [settings.DEFAULT_FROM_EMAIL]

            send_mail(subject, message, from_email, recipient_list, fail_silently=True)


class Sitemap(BaseModel):
    profile = models.ForeignKey(
        Profile,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="sitemap",
    )
    sitemap_url = models.URLField(
        help_text="The sitemap text",
    )
    client_label = models.CharField(
        max_length=120,
        blank=True,
        default="",
        help_text="Optional client/workspace label used for grouping sites",
    )
    pages_per_review = models.PositiveIntegerField(
        default=1, help_text="Number of pages to review per email"
    )
    review_cadence = models.CharField(
        max_length=20,
        choices=ReviewCadence.choices,
        default=ReviewCadence.DAILY,
        help_text="How often to send review emails",
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Whether this sitemap is still accessible and should be processed",
    )
    import_status = models.CharField(
        max_length=20,
        choices=SitemapImportStatus.choices,
        default=SitemapImportStatus.PENDING,
        help_text="Latest sitemap import or refresh status",
    )
    last_import_message = models.TextField(
        blank=True,
        default="",
        help_text="Safe summary of the latest sitemap import or refresh outcome",
    )
    last_import_started_at = models.DateTimeField(null=True, blank=True)
    last_import_finished_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.sitemap_url} - <{self.profile}>"

    # def get_absolute_url(self):
    #     return reverse("sitemap", kwargs={"slug": self.slug})


class Page(BaseModel):
    profile = models.ForeignKey(
        Profile,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="pages",
    )
    sitemap = models.ForeignKey(
        Sitemap,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="pages",
    )
    url = models.URLField(
        help_text="The page URL",
    )
    reviewed = models.BooleanField(default=False)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    last_review_email_sent_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Last time this page was included in a review email queue",
    )
    review_queue_attempts = models.PositiveIntegerField(
        default=0,
        help_text="How many queue cycles included this page in review emails",
    )
    needs_review = models.BooleanField(
        default=True, help_text="Whether this page needs to be reviewed"
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Whether this page is still present in the sitemap",
    )
    review_outcome = models.CharField(
        max_length=32,
        choices=ReviewOutcome.choices,
        default=ReviewOutcome.PENDING,
        help_text="Structured review outcome for API and agent workflows",
    )
    review_note = models.TextField(
        blank=True,
        default="",
        help_text="Profile-scoped structured note from the latest review action",
    )
    review_outcome_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.url} - <{self.profile}>"

    # def get_absolute_url(self):
    #     return reverse("page", kwargs={"slug": self.slug})


class EmailSent(BaseModel):
    profile = models.ForeignKey(
        Profile,
        on_delete=models.CASCADE,
        related_name="emails_sent",
    )

    def __str__(self):
        return f"{self.created_at} <{self.profile.user.email}>"


class EmailPreference(BaseModel):
    profile = models.ForeignKey(
        Profile,
        on_delete=models.CASCADE,
        related_name="email_preferences",
    )
    email_address = models.EmailField(help_text="Email address to receive notifications")
    enabled = models.BooleanField(
        default=True, help_text="Whether to send notifications to this email"
    )

    class Meta:
        unique_together = ("profile", "email_address")

    def __str__(self):
        return f"{self.email_address} ({'enabled' if self.enabled else 'disabled'})"


class WaitlistEntry(BaseModel):
    """A request for access. Rasul reviews each one and sends the invitation himself."""

    email = models.EmailField(unique=True)
    name = models.CharField(max_length=120, blank=True, default="")
    website = models.CharField(max_length=255, blank=True, default="")
    note = models.TextField(
        blank=True, default="", help_text="What the person wants to keep current"
    )
    status = models.CharField(
        max_length=16, choices=WaitlistStatus.choices, default=WaitlistStatus.PENDING
    )
    invite_token = models.CharField(max_length=64, unique=True, default=generate_invite_token)
    invited_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    user = models.OneToOneField(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="waitlist_entry"
    )
    source = models.CharField(
        max_length=64, blank=True, default="", help_text="Page or channel the request came from"
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "waitlist entries"

    def __str__(self):
        return f"{self.email} ({self.status})"

    def get_invite_url(self):
        return reverse("accept_invite", kwargs={"token": self.invite_token})


class ApiToken(BaseModel):
    """Bearer credential for the REST API and MCP endpoint. Only a hash is stored."""

    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="api_tokens")
    name = models.CharField(max_length=80)
    token_hash = models.CharField(max_length=64, unique=True)
    prefix = models.CharField(max_length=12, help_text="First characters, shown to identify it")
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    # Set for short-lived access tokens issued through OAuth; personal tokens do not expire.
    expires_at = models.DateTimeField(null=True, blank=True)
    oauth_grant = models.ForeignKey(
        "OAuthGrant", null=True, blank=True, on_delete=models.CASCADE, related_name="access_tokens"
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.prefix}...)"

    @classmethod
    def issue(cls, profile, name: str, *, expires_at=None, oauth_grant=None):
        """Create a token and return (record, plaintext). The plaintext is never stored."""
        from core.model_utils import generate_api_token, hash_api_token

        plaintext = generate_api_token()
        record = cls.objects.create(
            profile=profile,
            name=name.strip()[:80] or "API token",
            token_hash=hash_api_token(plaintext),
            prefix=plaintext[:10],
            expires_at=expires_at,
            oauth_grant=oauth_grant,
        )
        return record, plaintext

    @classmethod
    def authenticate(cls, plaintext: str | None):
        from core.model_utils import API_TOKEN_PREFIX, hash_api_token

        if not plaintext or not plaintext.startswith(API_TOKEN_PREFIX) or len(plaintext) > 200:
            return None
        record = (
            cls.objects.select_related("profile__user")
            .filter(token_hash=hash_api_token(plaintext), revoked_at__isnull=True)
            .first()
        )
        if not record or not record.profile.user.is_active:
            return None
        now = timezone.now()
        if record.expires_at and record.expires_at <= now:
            return None
        # One write a minute is enough to show whether a token is in use.
        if not record.last_used_at or (now - record.last_used_at).total_seconds() > 60:
            cls.objects.filter(pk=record.pk).update(last_used_at=now)
        return record


class OAuthClient(BaseModel):
    """An application registered through OAuth dynamic client registration (public client)."""

    client_id = models.CharField(max_length=64, unique=True, default=generate_oauth_client_id)
    name = models.CharField(max_length=120)
    redirect_uris = models.JSONField(default=list)

    def __str__(self):
        return f"{self.name} ({self.client_id})"


class OAuthGrant(BaseModel):
    """One person's approval of one application. Holds the current refresh token hash."""

    client = models.ForeignKey(OAuthClient, on_delete=models.CASCADE, related_name="grants")
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="oauth_grants")
    refresh_token_hash = models.CharField(max_length=64, unique=True)
    # Kept for one rotation so a replayed refresh token is recognised and the grant revoked.
    previous_refresh_token_hash = models.CharField(max_length=64, blank=True, default="")
    resource = models.CharField(max_length=255, blank=True, default="")
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.client.name} for {self.profile}"

    def revoke(self):
        now = timezone.now()
        self.revoked_at = now
        self.save(update_fields=["revoked_at", "updated_at"])
        self.access_tokens.filter(revoked_at__isnull=True).update(revoked_at=now)


class OAuthCode(BaseModel):
    """Single-use authorization code bound to a client, redirect URI and PKCE challenge."""

    code_hash = models.CharField(max_length=64, unique=True)
    client = models.ForeignKey(OAuthClient, on_delete=models.CASCADE, related_name="codes")
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="oauth_codes")
    redirect_uri = models.CharField(max_length=500)
    code_challenge = models.CharField(max_length=128)
    resource = models.CharField(max_length=255, blank=True, default="")
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    grant = models.ForeignKey(OAuthGrant, null=True, blank=True, on_delete=models.SET_NULL)


class FreshnessScan(BaseModel):
    """One stale content check of a sitemap. Runs as a chain of short background steps."""

    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="freshness_scans")
    sitemap = models.ForeignKey(Sitemap, on_delete=models.CASCADE, related_name="freshness_scans")
    status = models.CharField(max_length=16, choices=ScanStatus.choices, default=ScanStatus.QUEUED)
    trigger = models.CharField(
        max_length=16, choices=ScanTrigger.choices, default=ScanTrigger.MANUAL
    )
    # Each background step claims the next number, so a redelivered task does nothing.
    step = models.PositiveIntegerField(default=0)
    page_ids = models.JSONField(default=list)
    page_cursor = models.PositiveIntegerField(default=0)
    compare_cursor = models.PositiveIntegerField(default=0)
    pages_checked = models.PositiveIntegerField(default=0)
    pages_failed = models.PositiveIntegerField(default=0)
    findings_new = models.PositiveIntegerField(default=0)
    findings_fixed = models.PositiveIntegerField(default=0)
    message = models.TextField(blank=True, default="")
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    email_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Scan {self.pk} of {self.sitemap_id} ({self.status})"

    @property
    def in_progress(self) -> bool:
        return self.status in {ScanStatus.QUEUED, ScanStatus.RUNNING}


class PageFacts(BaseModel):
    """Checkable statements read from one page, kept until the page's text changes."""

    page = models.OneToOneField(Page, on_delete=models.CASCADE, related_name="facts_record")
    content_hash = models.CharField(max_length=64)
    title = models.CharField(max_length=300, blank=True, default="")
    facts = models.JSONField(default=list)
    expired = models.JSONField(default=list)
    checked_at = models.DateTimeField()

    class Meta:
        verbose_name_plural = "page facts"

    def __str__(self):
        return f"Facts for page {self.page_id}"


class Finding(BaseModel):
    """Something on a page that looks out of date, with evidence and a suggested correction.

    Staleaway never edits a website. Approving a finding records that a person agrees it
    should be fixed; the fix itself is made by the person or their agent.
    """

    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="findings")
    sitemap = models.ForeignKey(Sitemap, on_delete=models.CASCADE, related_name="findings")
    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="findings")
    scan = models.ForeignKey(
        FreshnessScan, null=True, blank=True, on_delete=models.SET_NULL, related_name="findings"
    )
    kind = models.CharField(max_length=16, choices=FindingKind.choices)
    category = models.CharField(max_length=24, blank=True, default="")
    severity = models.CharField(
        max_length=8, choices=FindingSeverity.choices, default=FindingSeverity.MEDIUM
    )
    title = models.CharField(max_length=200)
    explanation = models.TextField()
    original_text = models.TextField(help_text="Exact words found on the page")
    suggested_text = models.TextField(blank=True, default="")
    evidence = models.JSONField(default=list, help_text="[{url, quote}] supporting the finding")
    status = models.CharField(
        max_length=16, choices=FindingStatus.choices, default=FindingStatus.OPEN
    )
    # Same page, same words, same conflicting value: never raised twice, even once dismissed.
    fingerprint = models.CharField(max_length=64)
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True, default="")
    fixed_at = models.DateTimeField(null=True, blank=True)
    fixed_detected = models.BooleanField(
        default=False, help_text="A later scan no longer found the original words on the page"
    )
    last_seen_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["page", "fingerprint"], name="unique_finding_per_page")
        ]
        indexes = [models.Index(fields=["profile", "status"])]

    def __str__(self):
        return f"{self.title} ({self.status})"

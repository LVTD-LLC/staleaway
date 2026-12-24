from django.db import models


class ProfileStates(models.TextChoices):
    STRANGER = "stranger"
    SIGNED_UP = "signed_up"
    # Lifecycle analytics only. Access is decided by Profile.has_access.
    TRIAL_STARTED = "trial_started"
    TRIAL_ENDED = "trial_ended"
    SUBSCRIBED = "subscribed"
    CANCELLED = "cancelled"
    CHURNED = "churned"
    ACCOUNT_DELETED = "account_deleted"


class BlogPostStatus(models.TextChoices):
    DRAFT = "draft"
    PUBLISHED = "published"


class ReviewCadence(models.TextChoices):
    DAILY = "daily", "Daily"
    WEEKLY = "weekly", "Weekly"
    MONTHLY = "monthly", "Monthly"


class SitemapImportStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    QUEUED = "queued", "Queued"
    RUNNING = "running", "Running"
    SUCCEEDED = "succeeded", "Succeeded"
    FAILED = "failed", "Failed"


class ReviewOutcome(models.TextChoices):
    PENDING = "pending", "Pending"
    REVIEWED = "reviewed", "Reviewed"
    SKIPPED = "skipped", "Skipped"
    STALE = "stale", "Stale"
    NEEDS_FOLLOW_UP = "needs_follow_up", "Needs follow-up"


class WaitlistStatus(models.TextChoices):
    PENDING = "pending", "Waiting"
    INVITED = "invited", "Invited"
    ACCEPTED = "accepted", "Joined"
    DECLINED = "declined", "Declined"


class AccessLevel(models.TextChoices):
    """Why an account can, or cannot, use the product right now."""

    GRANDFATHERED = "grandfathered", "Pro (founding account)"
    SUBSCRIBED = "subscribed", "Pro"
    TRIAL = "trial", "Trial"
    EXPIRED = "expired", "Trial ended"


class ScanStatus(models.TextChoices):
    QUEUED = "queued", "Queued"
    RUNNING = "running", "Running"
    SUCCEEDED = "succeeded", "Finished"
    FAILED = "failed", "Failed"


class ScanTrigger(models.TextChoices):
    MANUAL = "manual", "Started by hand"
    SCHEDULED = "scheduled", "Weekly schedule"
    API = "api", "API or MCP"


class FindingKind(models.TextChoices):
    CONTRADICTION = "contradiction", "Pages disagree"
    EXPIRED = "expired", "Date has passed"


class FindingSeverity(models.TextChoices):
    HIGH = "high", "High"
    MEDIUM = "medium", "Medium"
    LOW = "low", "Low"


class FindingStatus(models.TextChoices):
    OPEN = "open", "To review"
    APPROVED = "approved", "Approved"
    DISMISSED = "dismissed", "Dismissed"
    FIXED = "fixed", "Fixed"

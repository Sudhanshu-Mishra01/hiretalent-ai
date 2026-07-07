from django.db import models
from django.conf import settings


class PlatformConfig(models.Model):
    """Key-value store for runtime-configurable platform settings."""
    key = models.CharField(max_length=100, unique=True)
    value = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.key

    @classmethod
    def get(cls, key, default=''):
        try:
            return cls.objects.get(key=key).value
        except cls.DoesNotExist:
            return default

    @classmethod
    def set(cls, key, value):
        obj, _ = cls.objects.update_or_create(key=key, defaults={'value': str(value)})
        return obj

    @classmethod
    def get_int(cls, key, default=0):
        try:
            return int(cls.objects.get(key=key).value)
        except (cls.DoesNotExist, ValueError, TypeError):
            return default

    @classmethod
    def get_bool(cls, key, default=False):
        v = cls.get(key, '').lower()
        if v in ('1', 'true', 'yes', 'on'):
            return True
        if v in ('0', 'false', 'no', 'off'):
            return False
        return default

    class Meta:
        ordering = ['key']


class AdminNote(models.Model):
    """Sticky note attached to an organization, visible to platform staff only."""
    organization = models.ForeignKey(
        'accounts.Organization', on_delete=models.CASCADE, related_name='admin_notes'
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='admin_notes_written'
    )
    body = models.TextField()
    pinned = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-pinned', '-created_at']

    def __str__(self):
        return f"Note on {self.organization.name} by {self.author}"


class ImpersonationLog(models.Model):
    """Audit trail: which staff member impersonated which user, when."""
    staff = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='impersonations_started'
    )
    target = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='impersonations_received'
    )
    organization = models.ForeignKey(
        'accounts.Organization', on_delete=models.SET_NULL, null=True
    )
    reason = models.CharField(max_length=255, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ['-started_at']

    def __str__(self):
        return f"{self.staff} impersonating {self.target}"


class Announcement(models.Model):
    """Banner shown across all org dashboards (e.g. maintenance notice)."""
    LEVEL_CHOICES = [
        ('INFO', 'Info'),
        ('WARN', 'Warning'),
        ('CRITICAL', 'Critical'),
    ]
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    level = models.CharField(max_length=10, choices=LEVEL_CHOICES, default='INFO')
    is_active = models.BooleanField(default=True)
    show_to_super_admins_only = models.BooleanField(default=False)
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-is_active', '-created_at']

    def __str__(self):
        return f"[{self.level}] {self.title}"

    @classmethod
    def current(cls):
        from django.utils import timezone
        now = timezone.now()
        qs = cls.objects.filter(is_active=True)
        qs = qs.filter(models.Q(starts_at__isnull=True) | models.Q(starts_at__lte=now))
        qs = qs.filter(models.Q(ends_at__isnull=True) | models.Q(ends_at__gte=now))
        return qs.first()


class MarketingCampaign(models.Model):
    """A targeted message (email + in-app) sent to a cohort of org admins."""
    AUDIENCE_CHOICES = [
        ('ALL', 'All organizations'),
        ('PLAN', 'On a specific plan'),
        ('NO_PLAN', 'No active subscription'),
        ('TRIALING', 'Currently trialing'),
        ('LOW_TOKENS', 'Low token balance (<50)'),
        ('NEW_SIGNUPS', 'New signups (last 30 days)'),
        ('INACTIVE', 'Inactive 30+ days'),
    ]
    CHANNEL_CHOICES = [
        ('EMAIL', 'Email only'),
        ('IN_APP', 'In-app banner only'),
        ('BOTH', 'Email + In-app banner'),
    ]
    STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('SCHEDULED', 'Scheduled'),
        ('SENDING', 'Sending'),
        ('SENT', 'Sent'),
        ('CANCELED', 'Canceled'),
    ]

    name = models.CharField(max_length=200, help_text='Internal name — what is this campaign about?')
    audience = models.CharField(max_length=20, choices=AUDIENCE_CHOICES, default='ALL')
    audience_plan_tier = models.CharField(max_length=20, blank=True, help_text='Used when audience=PLAN')

    channel = models.CharField(max_length=10, choices=CHANNEL_CHOICES, default='BOTH')
    subject = models.CharField(max_length=200, help_text='Email subject / banner headline')
    body = models.TextField(help_text='Markdown supported')
    cta_label = models.CharField(max_length=80, blank=True)
    cta_url = models.URLField(blank=True)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')
    scheduled_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    recipient_count = models.PositiveIntegerField(default=0)
    sent_count = models.PositiveIntegerField(default=0)
    failed_count = models.PositiveIntegerField(default=0)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='campaigns_created'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.name} [{self.status}]"


class CampaignDelivery(models.Model):
    """Per-recipient record of a campaign send (for tracking open/click)."""
    campaign = models.ForeignKey(MarketingCampaign, on_delete=models.CASCADE, related_name='deliveries')
    organization = models.ForeignKey('accounts.Organization', on_delete=models.CASCADE)
    recipient_email = models.EmailField()
    sent_at = models.DateTimeField(null=True, blank=True)
    opened_at = models.DateTimeField(null=True, blank=True)
    clicked_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True)

    class Meta:
        ordering = ['-sent_at']
        unique_together = ('campaign', 'organization', 'recipient_email')

    def __str__(self):
        return f"{self.campaign.name} → {self.recipient_email}"

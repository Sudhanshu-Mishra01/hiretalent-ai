from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class Organization(models.Model):
    name = models.CharField(max_length=255)
    slug = models.SlugField(unique=True)
    logo = models.ImageField(upload_to='org_logos/', blank=True, null=True)
    industry = models.CharField(max_length=100, blank=True)
    website = models.URLField(blank=True)
    size = models.CharField(max_length=50, blank=True, choices=[
        ('1-10', '1-10'), ('11-50', '11-50'), ('51-200', '51-200'),
        ('201-500', '201-500'), ('500+', '500+'),
    ])
    token_balance = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    billing_email = models.EmailField(blank=True)

    def __str__(self):
        return self.name

    def has_tokens(self, required):
        return self.token_balance >= required

    def deduct_tokens(self, amount, action, user=None):
        from apps.subscriptions.models import TokenTransaction
        if self.token_balance < amount:
            raise ValueError(f"Insufficient tokens. Need {amount}, have {self.token_balance}.")
        self.token_balance -= amount
        self.save(update_fields=['token_balance'])
        TokenTransaction.objects.create(
            organization=self,
            action=action,
            tokens_used=amount,
            performed_by=user,
        )

    def add_tokens(self, amount, reason='ADMIN_GRANT', user=None):
        from apps.subscriptions.models import TokenTransaction
        self.token_balance += amount
        self.save(update_fields=['token_balance'])
        TokenTransaction.objects.create(
            organization=self,
            action='ADMIN_GRANT',
            tokens_used=-amount,  # Negative = grant
            performed_by=user,
            notes=reason,
        )

    def has_addon(self, addon_type):
        return self.addons.filter(addon_type=addon_type, is_enabled=True).exists()

    class Meta:
        ordering = ['name']


class OrgAddOn(models.Model):
    ADD_ON_CHOICES = [
        ('JOB_BOARD_POSTING', 'Job Board Auto-Posting'),
        ('BULK_SCREENING',    'Bulk Resume Screening'),
        ('ADVANCED_REPORTS',  'Advanced Analytics'),
        ('WHATSAPP_NOTIF',    'WhatsApp Notifications'),
        ('LINKEDIN_LEADS',    'LinkedIn Lead Extraction'),
        ('BULK_EMAIL',        'Bulk Email Campaigns'),
    ]
    REQUEST_STATUS_CHOICES = [
        ('REQUESTED',        'Requested'),
        ('PENDING_PAYMENT',  'Pending Payment'),
        ('ACTIVE',           'Active'),
        ('REJECTED',         'Rejected'),
        ('CANCELLED',        'Cancelled'),
    ]
    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name='addons'
    )
    addon_type      = models.CharField(max_length=50, choices=ADD_ON_CHOICES)
    is_enabled      = models.BooleanField(default=False)
    request_status  = models.CharField(max_length=20, choices=REQUEST_STATUS_CHOICES, default='REQUESTED')
    activated_by    = models.ForeignKey(
        'CustomUser', on_delete=models.SET_NULL, null=True, blank=True
    )
    activated_at    = models.DateTimeField(auto_now_add=True)
    expires_at      = models.DateTimeField(null=True, blank=True)
    price_paid      = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    stripe_session_id = models.CharField(max_length=200, blank=True)
    notes           = models.TextField(blank=True)

    class Meta:
        unique_together = ('organization', 'addon_type')

    def __str__(self):
        status = "ON" if self.is_enabled else "OFF"
        return f"{self.organization.name} | {self.get_addon_type_display()} [{status}]"




class CustomUser(AbstractUser):
    ROLE_CHOICES = [
        ('ADMIN', 'Admin'),
        ('HR', 'HR Manager'),
        ('VIEWER', 'Viewer'),
    ]
    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE,
        related_name='members', null=True, blank=True
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='HR')
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True)
    phone = models.CharField(max_length=20, blank=True)
    is_org_admin = models.BooleanField(default=False)
    # Granular permissions org admins can grant to HR/team members
    can_manage_aptitude_tests = models.BooleanField(default=False, help_text='Can create and edit aptitude tests')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.get_full_name() or self.username} ({self.organization})"

    @property
    def is_admin(self):
        return self.role == 'ADMIN' or self.is_org_admin

    @property
    def can_manage_aptitude(self):
        """True if user can create/edit aptitude tests (admins automatically can)."""
        return self.is_admin or self.can_manage_aptitude_tests

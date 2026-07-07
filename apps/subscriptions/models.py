from django.db import models
from django.conf import settings


class TokenPlan(models.Model):
    """Top-up token packs (one-off purchases — e.g. 'Buy 500 tokens for $40')."""
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    tokens_included = models.IntegerField()
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    is_free = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    stripe_price_id = models.CharField(max_length=100, blank=True, help_text='Stripe Price ID (price_xxx)')
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['sort_order', 'price']

    def __str__(self):
        return f"{self.name} ({self.tokens_included} tokens)"


class PricingPlan(models.Model):
    """Recurring subscription tiers (Starter / Pro / Business / Enterprise)."""
    TIER_CHOICES = [
        ('STARTER', 'Starter'),
        ('PROFESSIONAL', 'Professional'),
        ('BUSINESS', 'Business'),
        ('ENTERPRISE', 'Enterprise'),
    ]
    INTERVAL_CHOICES = [('month', 'Monthly'), ('year', 'Annual')]

    tier = models.CharField(max_length=20, choices=TIER_CHOICES, unique=True)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    interval = models.CharField(max_length=10, choices=INTERVAL_CHOICES, default='month')

    monthly_tokens = models.IntegerField(default=0, help_text='Tokens included per billing period')
    max_seats = models.IntegerField(default=0, help_text='0 = unlimited')
    features = models.JSONField(default=list, blank=True, help_text='List of feature strings (for the marketing/upgrade card)')
    included_addons = models.JSONField(default=list, blank=True, help_text='List of addon_type keys auto-enabled with this plan')

    stripe_price_id = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)
    is_recommended = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['sort_order', 'price']

    def __str__(self):
        return f"{self.name} (${self.price}/{self.interval})"


class OrgSubscription(models.Model):
    """An organization's active subscription to a PricingPlan (Stripe-managed)."""
    STATUS_CHOICES = [
        ('TRIALING', 'Trialing'),
        ('ACTIVE', 'Active'),
        ('PAST_DUE', 'Past Due'),
        ('CANCELED', 'Canceled'),
        ('INCOMPLETE', 'Incomplete'),
    ]

    organization = models.ForeignKey(
        'accounts.Organization', on_delete=models.CASCADE, related_name='subscriptions'
    )
    pricing_plan = models.ForeignKey(
        PricingPlan, on_delete=models.SET_NULL, null=True, blank=True, related_name='subscriptions'
    )
    # Legacy field for token-pack subscriptions
    plan = models.ForeignKey(TokenPlan, on_delete=models.SET_NULL, null=True, blank=True)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='ACTIVE')
    stripe_customer_id = models.CharField(max_length=100, blank=True)
    stripe_subscription_id = models.CharField(max_length=100, blank=True)
    current_period_start = models.DateTimeField(null=True, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    cancel_at_period_end = models.BooleanField(default=False)
    trial_ends_at = models.DateTimeField(null=True, blank=True)

    start_date = models.DateTimeField(auto_now_add=True)
    end_date = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['-start_date']

    def __str__(self):
        plan_name = self.pricing_plan.name if self.pricing_plan else (self.plan.name if self.plan else 'No plan')
        return f"{self.organization.name} — {plan_name} [{self.status}]"


class Payment(models.Model):
    """Record of a one-off or recurring payment via Stripe."""
    KIND_CHOICES = [
        ('SUBSCRIPTION', 'Subscription'),
        ('TOKEN_PACK', 'Token Pack'),
        ('ADDON', 'Add-on Purchase'),
        ('REFUND', 'Refund'),
    ]
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('SUCCEEDED', 'Succeeded'),
        ('FAILED', 'Failed'),
        ('REFUNDED', 'Refunded'),
    ]

    organization = models.ForeignKey(
        'accounts.Organization', on_delete=models.CASCADE, related_name='payments'
    )
    kind = models.CharField(max_length=20, choices=KIND_CHOICES)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default='USD')
    description = models.CharField(max_length=255, blank=True)

    # Stripe references
    stripe_payment_intent_id = models.CharField(max_length=100, blank=True)
    stripe_checkout_session_id = models.CharField(max_length=100, blank=True)
    stripe_invoice_id = models.CharField(max_length=100, blank=True)

    # What was bought (links — only one populated)
    token_plan = models.ForeignKey(TokenPlan, on_delete=models.SET_NULL, null=True, blank=True)
    pricing_plan = models.ForeignKey(PricingPlan, on_delete=models.SET_NULL, null=True, blank=True)
    addon_type = models.CharField(max_length=50, blank=True, help_text='Addon key if kind=ADDON')

    initiated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='payments_initiated',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.organization.name} {self.amount} {self.currency} [{self.status}]"


class StripeWebhookEvent(models.Model):
    """Log of received Stripe webhook events for idempotency + audit."""
    stripe_event_id = models.CharField(max_length=100, unique=True)
    event_type = models.CharField(max_length=100)
    payload = models.JSONField(default=dict)
    processed = models.BooleanField(default=False)
    error = models.TextField(blank=True)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-received_at']

    def __str__(self):
        return f"{self.event_type} — {self.stripe_event_id}"


class TokenTransaction(models.Model):
    ACTION_CHOICES = [
        ('JD_GENERATION', 'JD Generation'),
        ('RESUME_SCREEN', 'Resume Screening'),
        ('AI_INTERVIEW', 'AI Interview'),
        ('INTERVIEW_EVALUATION', 'Interview Evaluation'),
        ('LINKEDIN_EXTRACTION', 'LinkedIn Lead Extraction'),
        ('ADMIN_GRANT', 'Admin Grant'),
        ('MANUAL_GRANT', 'Manual Token Grant'),
        ('PLAN_PURCHASE', 'Plan Purchase'),
    ]
    organization = models.ForeignKey(
        'accounts.Organization', on_delete=models.CASCADE, related_name='token_transactions'
    )
    action = models.CharField(max_length=50, choices=ACTION_CHOICES)
    tokens_used = models.IntegerField()  # negative for deductions, positive for grants
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='token_actions'
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.organization.name} | {self.action} | {self.tokens_used} tokens"

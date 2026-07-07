"""Stripe integration — reads keys from PlatformConfig with env fallback."""
import stripe
from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta

from apps.dashboard.models import PlatformConfig


def _get_stripe_key(name, default=''):
    """Read a Stripe credential from PlatformConfig (DB), falling back to settings.py."""
    return PlatformConfig.get(name, getattr(settings, name.upper(), default))


def configure_stripe():
    """Set the stripe.api_key for this request. Returns True if configured."""
    key = _get_stripe_key('stripe_secret_key')
    if not key:
        return False
    stripe.api_key = key
    return True


def is_stripe_enabled():
    return bool(_get_stripe_key('stripe_secret_key'))


def get_publishable_key():
    return _get_stripe_key('stripe_public_key')


def get_webhook_secret():
    return _get_stripe_key('stripe_webhook_secret')


def get_or_create_customer(organization):
    """Ensure the org has a Stripe Customer record. Returns customer_id."""
    if not configure_stripe():
        return None

    # Look for an existing subscription record with a customer ID
    sub = organization.subscriptions.exclude(stripe_customer_id='').first()
    if sub and sub.stripe_customer_id:
        return sub.stripe_customer_id

    # Create a new customer
    cust = stripe.Customer.create(
        name=organization.name,
        email=organization.billing_email or '',
        metadata={'organization_id': organization.id, 'organization_name': organization.name},
    )
    return cust.id


def create_checkout_session_for_token_pack(organization, token_plan, user, request):
    """Create a Stripe Checkout session for a one-off token pack purchase."""
    if not configure_stripe():
        raise RuntimeError('Stripe is not configured')

    customer_id = get_or_create_customer(organization)
    success_url = request.build_absolute_uri(reverse('dashboard:payment_success')) + '?session_id={CHECKOUT_SESSION_ID}'
    cancel_url = request.build_absolute_uri(reverse('dashboard:buy_tokens'))

    line_items = []
    if token_plan.stripe_price_id:
        line_items.append({'price': token_plan.stripe_price_id, 'quantity': 1})
    else:
        line_items.append({
            'price_data': {
                'currency': 'usd',
                'unit_amount': int(token_plan.price * 100),
                'product_data': {
                    'name': token_plan.name,
                    'description': f'{token_plan.tokens_included} AI tokens for {organization.name}',
                },
            },
            'quantity': 1,
        })

    session = stripe.checkout.Session.create(
        customer=customer_id,
        mode='payment',
        line_items=line_items,
        success_url=success_url,
        cancel_url=cancel_url,
        metadata={
            'kind': 'TOKEN_PACK',
            'organization_id': str(organization.id),
            'token_plan_id': str(token_plan.id),
            'initiated_by_user_id': str(user.id),
        },
    )

    # Record a pending Payment
    from .models import Payment
    Payment.objects.create(
        organization=organization,
        kind='TOKEN_PACK',
        status='PENDING',
        amount=token_plan.price,
        currency='USD',
        description=f'Token pack: {token_plan.name}',
        stripe_checkout_session_id=session.id,
        token_plan=token_plan,
        initiated_by=user,
    )
    return session


def create_checkout_session_for_subscription(organization, pricing_plan, user, request):
    """Create a Stripe Checkout session for a recurring subscription."""
    if not configure_stripe():
        raise RuntimeError('Stripe is not configured')
    if not pricing_plan.stripe_price_id:
        raise RuntimeError(f'PricingPlan {pricing_plan.name} has no stripe_price_id set')

    customer_id = get_or_create_customer(organization)
    success_url = request.build_absolute_uri(reverse('dashboard:payment_success')) + '?session_id={CHECKOUT_SESSION_ID}'
    cancel_url = request.build_absolute_uri(reverse('dashboard:pricing'))

    session = stripe.checkout.Session.create(
        customer=customer_id,
        mode='subscription',
        line_items=[{'price': pricing_plan.stripe_price_id, 'quantity': 1}],
        success_url=success_url,
        cancel_url=cancel_url,
        subscription_data={
            'metadata': {
                'organization_id': str(organization.id),
                'pricing_plan_id': str(pricing_plan.id),
            },
        },
        metadata={
            'kind': 'SUBSCRIPTION',
            'organization_id': str(organization.id),
            'pricing_plan_id': str(pricing_plan.id),
            'initiated_by_user_id': str(user.id),
        },
    )

    from .models import Payment
    Payment.objects.create(
        organization=organization,
        kind='SUBSCRIPTION',
        status='PENDING',
        amount=pricing_plan.price,
        currency='USD',
        description=f'Subscription: {pricing_plan.name}',
        stripe_checkout_session_id=session.id,
        pricing_plan=pricing_plan,
        initiated_by=user,
    )
    return session


def create_customer_portal_session(organization, return_url):
    """Send the customer to Stripe's hosted billing portal."""
    if not configure_stripe():
        return None
    customer_id = get_or_create_customer(organization)
    if not customer_id:
        return None
    return stripe.billing_portal.Session.create(customer=customer_id, return_url=return_url)


def verify_webhook(payload, sig_header):
    """Verify the webhook signature and return the event, or None if invalid."""
    secret = get_webhook_secret()
    if not secret:
        return None
    try:
        return stripe.Webhook.construct_event(payload, sig_header, secret)
    except (ValueError, stripe.error.SignatureVerificationError):
        return None


def handle_webhook_event(event):
    """Process a verified Stripe webhook event. Idempotent via StripeWebhookEvent."""
    from .models import Payment, OrgSubscription, StripeWebhookEvent, PricingPlan, TokenPlan
    from apps.accounts.models import Organization

    # Idempotency check
    log, created = StripeWebhookEvent.objects.get_or_create(
        stripe_event_id=event.get('id'),
        defaults={'event_type': event.get('type', ''), 'payload': dict(event)},
    )
    if not created and log.processed:
        return  # already handled

    try:
        et = event.get('type', '')
        data = event.get('data', {}).get('object', {})

        if et == 'checkout.session.completed':
            metadata = data.get('metadata') or {}
            kind = metadata.get('kind')
            org_id = metadata.get('organization_id')
            session_id = data.get('id')
            org = Organization.objects.filter(id=org_id).first() if org_id else None
            if not org:
                raise ValueError(f'Org {org_id} not found')

            # Mark the Payment row succeeded
            payment = Payment.objects.filter(stripe_checkout_session_id=session_id).first()
            if payment:
                payment.status = 'SUCCEEDED'
                payment.stripe_payment_intent_id = data.get('payment_intent') or ''
                payment.completed_at = timezone.now()
                payment.save()

            if kind == 'TOKEN_PACK':
                plan_id = metadata.get('token_plan_id')
                plan = TokenPlan.objects.filter(id=plan_id).first() if plan_id else None
                if plan:
                    org.add_tokens(plan.tokens_included, reason=f'Token pack purchase: {plan.name}')

            elif kind == 'SUBSCRIPTION':
                plan_id = metadata.get('pricing_plan_id')
                plan = PricingPlan.objects.filter(id=plan_id).first() if plan_id else None
                if plan:
                    sub, _ = OrgSubscription.objects.update_or_create(
                        organization=org,
                        stripe_subscription_id=data.get('subscription') or '',
                        defaults={
                            'pricing_plan': plan,
                            'status': 'ACTIVE',
                            'stripe_customer_id': data.get('customer') or '',
                            'is_active': True,
                            'start_date': timezone.now(),
                        },
                    )
                    # Grant monthly tokens
                    if plan.monthly_tokens:
                        org.add_tokens(plan.monthly_tokens, reason=f'{plan.name} subscription start')

        elif et == 'invoice.payment_succeeded':
            # Recurring renewal — re-grant monthly tokens
            sub_id = data.get('subscription')
            sub = OrgSubscription.objects.filter(stripe_subscription_id=sub_id).first() if sub_id else None
            if sub and sub.pricing_plan and sub.pricing_plan.monthly_tokens:
                sub.organization.add_tokens(
                    sub.pricing_plan.monthly_tokens,
                    reason=f'{sub.pricing_plan.name} renewal',
                )
            if sub:
                sub.status = 'ACTIVE'
                sub.save(update_fields=['status'])

        elif et == 'customer.subscription.updated':
            sub_id = data.get('id')
            status = data.get('status', '').upper()
            sub = OrgSubscription.objects.filter(stripe_subscription_id=sub_id).first()
            if sub:
                status_map = {
                    'TRIALING': 'TRIALING', 'ACTIVE': 'ACTIVE', 'PAST_DUE': 'PAST_DUE',
                    'CANCELED': 'CANCELED', 'INCOMPLETE': 'INCOMPLETE',
                }
                sub.status = status_map.get(status, sub.status)
                sub.cancel_at_period_end = data.get('cancel_at_period_end', False)
                cps = data.get('current_period_start')
                cpe = data.get('current_period_end')
                if cps:
                    sub.current_period_start = timezone.datetime.fromtimestamp(cps, tz=timezone.utc)
                if cpe:
                    sub.current_period_end = timezone.datetime.fromtimestamp(cpe, tz=timezone.utc)
                sub.save()

        elif et == 'customer.subscription.deleted':
            sub_id = data.get('id')
            sub = OrgSubscription.objects.filter(stripe_subscription_id=sub_id).first()
            if sub:
                sub.status = 'CANCELED'
                sub.is_active = False
                sub.end_date = timezone.now()
                sub.save()

        log.processed = True
        log.save(update_fields=['processed'])
    except Exception as e:
        log.error = str(e)[:1000]
        log.save(update_fields=['error'])
        raise

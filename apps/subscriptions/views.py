from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.http import HttpResponse, JsonResponse

from .models import PricingPlan, TokenPlan, OrgSubscription, Payment
from . import stripe_service


@login_required
def pricing_page(request):
    """Public-style pricing comparison + upgrade buttons."""
    plans = PricingPlan.objects.filter(is_active=True).order_by('sort_order', 'price')
    current_sub = OrgSubscription.objects.filter(
        organization=request.user.organization, is_active=True,
    ).select_related('pricing_plan').first()
    return render(request, 'subscriptions/pricing.html', {
        'plans': plans,
        'current_sub': current_sub,
        'stripe_enabled': stripe_service.is_stripe_enabled(),
    })


@login_required
@require_POST
def checkout_subscription(request, plan_id):
    """Start a Stripe Checkout for a recurring subscription."""
    if not request.user.is_admin:
        messages.error(request, 'Only org admins can change subscriptions.')
        return redirect('subscriptions:pricing')
    plan = get_object_or_404(PricingPlan, pk=plan_id, is_active=True)
    if not stripe_service.is_stripe_enabled():
        messages.error(request, 'Payments are not configured. Contact the platform admin.')
        return redirect('subscriptions:pricing')

    try:
        session = stripe_service.create_checkout_session_for_subscription(
            request.user.organization, plan, request.user, request,
        )
        return redirect(session.url)
    except Exception as e:
        messages.error(request, f'Could not start checkout: {e}')
        return redirect('subscriptions:pricing')


@login_required
@require_POST
def checkout_token_pack(request, plan_id):
    """Start a Stripe Checkout for a one-off token pack."""
    if not request.user.is_admin:
        messages.error(request, 'Only org admins can purchase tokens.')
        return redirect('dashboard:buy_tokens')
    plan = get_object_or_404(TokenPlan, pk=plan_id, is_active=True)
    if not stripe_service.is_stripe_enabled():
        messages.error(request, 'Payments are not configured. Contact the platform admin.')
        return redirect('dashboard:buy_tokens')

    try:
        session = stripe_service.create_checkout_session_for_token_pack(
            request.user.organization, plan, request.user, request,
        )
        return redirect(session.url)
    except Exception as e:
        messages.error(request, f'Could not start checkout: {e}')
        return redirect('dashboard:buy_tokens')


@login_required
def billing_portal(request):
    """Send the org admin to Stripe's Customer Portal."""
    if not request.user.is_admin:
        messages.error(request, 'Only org admins can manage billing.')
        return redirect('dashboard:home')

    return_url = request.build_absolute_uri('/dashboard/')
    portal = stripe_service.create_customer_portal_session(request.user.organization, return_url)
    if portal:
        return redirect(portal.url)
    messages.error(request, 'Could not open billing portal. Make sure Stripe is configured and you have an active subscription.')
    return redirect('dashboard:home')


@csrf_exempt
def stripe_webhook(request):
    """Receive Stripe webhook events."""
    payload = request.body
    sig = request.META.get('HTTP_STRIPE_SIGNATURE', '')
    event = stripe_service.verify_webhook(payload, sig)
    if event is None:
        return HttpResponse(status=400)
    try:
        stripe_service.handle_webhook_event(event)
    except Exception:
        # Already logged in StripeWebhookEvent; return 200 so Stripe doesn't keep retrying for code bugs
        pass
    return HttpResponse(status=200)

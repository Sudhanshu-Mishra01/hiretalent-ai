from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib import messages
from django.views.decorators.http import require_POST
from django.db import models
from django.db.models import Sum, Count, Avg, Q
from django.http import JsonResponse, HttpResponse
from django.utils import timezone
import datetime
from apps.hiring.models import Job, Application
from apps.subscriptions.models import TokenTransaction, TokenPlan
from apps.accounts.models import Organization, CustomUser
from .models import PlatformConfig


@login_required
def home(request):
    """Smart routing based on user role."""
    user = request.user

    # Super admin / staff → platform overview
    if user.is_superuser or user.is_staff:
        return command_center(request)

    org = user.organization
    if not org:
        messages.info(request, "Please create or join an organization first.")
        return redirect('accounts:register')

    # Org Admin → full org dashboard
    if user.is_admin:
        return org_admin_dashboard(request, org)

    # HR / Viewer → HR pipeline dashboard
    return hr_dashboard(request, org)


def org_admin_dashboard(request, org):
    import datetime
    from django.utils import timezone
    now = timezone.now()
    this_week = now - datetime.timedelta(days=7)
    last_week = now - datetime.timedelta(days=14)

    jobs = Job.objects.filter(organization=org).order_by('-created_at')
    all_apps = Application.objects.filter(job__organization=org)
    recent_apps = all_apps.order_by('-applied_at')[:6]
    recent_txns = TokenTransaction.objects.filter(organization=org).order_by('-created_at')[:5]

    total_apps = all_apps.count()
    hired_count = all_apps.filter(status='HIRED').count()
    shortlisted_count = all_apps.filter(status='SHORTLISTED').count()

    # Week-over-week deltas
    apps_this_week = all_apps.filter(applied_at__gte=this_week).count()
    apps_last_week = all_apps.filter(applied_at__gte=last_week, applied_at__lt=this_week).count()
    apps_delta = apps_this_week - apps_last_week

    # Conversion rates
    hire_rate = round(hired_count / total_apps * 100, 1) if total_apps else 0
    shortlist_rate = round(shortlisted_count / total_apps * 100, 1) if total_apps else 0
    screen_rate = round(all_apps.filter(ai_score__isnull=False).count() / total_apps * 100, 1) if total_apps else 0

    # Time to hire (approximate: use updated_at for HIRED apps vs applied_at)
    hired_apps = all_apps.filter(status='HIRED').values_list('applied_at', 'updated_at')
    if hired_apps:
        avg_days = sum((u - a).days for a, u in hired_apps) / len(hired_apps)
        avg_time_to_hire = round(avg_days, 1)
    else:
        avg_time_to_hire = None

    stats = {
        'active_jobs': jobs.filter(status='ACTIVE').count(),
        'total_applications': total_apps,
        'shortlisted': shortlisted_count,
        'interviews_done': all_apps.filter(status='INTERVIEW_DONE').count(),
        'hired': hired_count,
        'token_balance': org.token_balance,
        'apps_this_week': apps_this_week,
        'apps_delta': apps_delta,
        'hire_rate': hire_rate,
        'shortlist_rate': shortlist_rate,
        'screen_rate': screen_rate,
        'avg_time_to_hire': avg_time_to_hire,
    }

    # Pipeline funnel
    pipeline = {
        'applied': all_apps.filter(status='APPLIED').count(),
        'screening': all_apps.filter(status='SCREENING').count(),
        'shortlisted': shortlisted_count,
        'interview': all_apps.filter(status__in=['INTERVIEW_SCHEDULED', 'INTERVIEW_DONE']).count(),
        'offered': all_apps.filter(status='OFFERED').count(),
        'hired': hired_count,
    }
    total_pipeline = sum(pipeline.values()) or 1
    pipeline_pcts = {k: max(int(v / total_pipeline * 100), 2) for k, v in pipeline.items()}

    # AI efficiency metrics
    screened = all_apps.filter(ai_score__isnull=False)
    ai_metrics = {
        'avg_score': round(screened.aggregate(avg=Avg('ai_score'))['avg'] or 0, 1),
        'screened_count': screened.count(),
        'pending_count': all_apps.filter(ai_score__isnull=True).count(),
        'top_candidates': screened.filter(ai_score__gte=75).count(),
    }

    # Weekly applications trend (last 4 weeks)
    weekly_trend = []
    for i in range(3, -1, -1):
        week_start = now - datetime.timedelta(weeks=i+1)
        week_end = now - datetime.timedelta(weeks=i)
        count = all_apps.filter(applied_at__gte=week_start, applied_at__lt=week_end).count()
        weekly_trend.append({'label': week_start.strftime('W%U'), 'count': count})
    max_trend = max(w['count'] for w in weekly_trend) or 1
    for w in weekly_trend:
        w['height'] = max(int(w['count'] / max_trend * 80), 4)

    return render(request, 'dashboard/org_admin.html', {
        'stats': stats,
        'pipeline': pipeline,
        'pipeline_pcts': pipeline_pcts,
        'ai_metrics': ai_metrics,
        'jobs': jobs[:5],
        'recent_apps': recent_apps,
        'recent_txns': recent_txns,
        'weekly_trend': weekly_trend,
    })


def hr_dashboard(request, org):
    my_jobs = Job.objects.filter(organization=org, created_by=request.user).order_by('-created_at')
    my_apps = Application.objects.filter(job__in=my_jobs)
    recent_apps = my_apps.order_by('-applied_at')[:8]
    stats = {
        'my_active_jobs': my_jobs.filter(status='ACTIVE').count(),
        'my_total_apps': my_apps.count(),
        'my_screened': my_apps.filter(ai_score__isnull=False).count(),
        'my_shortlisted': my_apps.filter(status='SHORTLISTED').count(),
        'pending_screening': my_apps.filter(ai_score__isnull=True).count(),
    }
    return render(request, 'dashboard/hr_dashboard.html', {
        'my_jobs': my_jobs,
        'recent_apps': recent_apps,
        'stats': stats,
    })


@login_required
def token_management(request):
    import datetime
    from django.utils import timezone
    org = request.user.organization
    if not org and not request.user.is_superuser:
        return redirect('accounts:register')

    action_filter = request.GET.get('action', '')
    now = timezone.now()
    thirty_days_ago = now - datetime.timedelta(days=30)

    if request.user.is_superuser:
        base_qs = TokenTransaction.objects.all()
        token_balance = 0
    else:
        base_qs = TokenTransaction.objects.filter(organization=org)
        token_balance = org.token_balance

    if action_filter:
        txn_qs = base_qs.filter(action=action_filter)
    else:
        txn_qs = base_qs

    transactions = txn_qs.order_by('-created_at')[:100]

    # Compute stats from full base queryset (not filtered)
    deductions = base_qs.filter(tokens_used__gt=0)
    grants = base_qs.filter(tokens_used__lt=0)
    total_deducted = deductions.aggregate(t=Sum('tokens_used'))['t'] or 0
    total_granted = abs(grants.aggregate(t=Sum('tokens_used'))['t'] or 0)

    # Usage by action category
    usage_by_action = (
        deductions
        .values('action')
        .annotate(total=Sum('tokens_used'))
        .order_by('-total')
    )
    total_for_pct = sum(r['total'] for r in usage_by_action) or 1
    action_labels = {
        'JD_GENERATION': ('JD Generation', '#818CF8', 'file-text'),
        'RESUME_SCREEN': ('Resume Screening', '#22D3EE', 'scan-face'),
        'AI_INTERVIEW': ('AI Interview', '#FCD34D', 'video'),
        'INTERVIEW_EVALUATION': ('Interview Eval', '#34D399', 'check-circle'),
        'LINKEDIN_EXTRACTION': ('LinkedIn Leads', '#F97316', 'linkedin'),
        'ADMIN_GRANT': ('Admin Grant', '#A78BFA', 'gift'),
        'MANUAL_GRANT': ('Manual Grant', '#A78BFA', 'gift'),
        'PLAN_PURCHASE': ('Plan Purchase', '#34D399', 'shopping-cart'),
    }
    usage_breakdown = []
    for row in usage_by_action:
        label, color, icon = action_labels.get(row['action'], (row['action'], '#94A3B8', 'zap'))
        usage_breakdown.append({
            'action': row['action'],
            'label': label,
            'color': color,
            'icon': icon,
            'total': row['total'],
            'pct': int(row['total'] / total_for_pct * 100),
        })

    # Last 30 days activity
    recent_deducted = deductions.filter(created_at__gte=thirty_days_ago).aggregate(t=Sum('tokens_used'))['t'] or 0
    recent_granted = abs(grants.filter(created_at__gte=thirty_days_ago).aggregate(t=Sum('tokens_used'))['t'] or 0)
    net_30days = recent_granted - recent_deducted

    action_choices = TokenTransaction.ACTION_CHOICES

    return render(request, 'dashboard/tokens.html', {
        'transactions': transactions,
        'total_deducted': total_deducted,
        'total_granted': total_granted,
        'token_balance': token_balance,
        'usage_breakdown': usage_breakdown,
        'action_filter': action_filter,
        'action_choices': action_choices,
        'recent_deducted': recent_deducted,
        'recent_granted': recent_granted,
        'net_30days': net_30days,
    })


@login_required
def org_settings(request):
    org = request.user.organization
    if not org:
        return redirect('accounts:register')
    if not request.user.is_admin:
        messages.error(request, "You don't have permission to view org settings.")
        return redirect('dashboard:home')
    
    if request.method == 'POST':
        # Simple update logic for now
        org.name = request.POST.get('name', org.name)
        org.industry = request.POST.get('industry', org.industry)
        org.size = request.POST.get('size', org.size)
        org.billing_email = request.POST.get('billing_email', org.billing_email)
        org.save()
        messages.success(request, "Organization settings updated.")
        return redirect('dashboard:org_settings')

    return render(request, 'dashboard/org_settings.html', {
        'org': org,
    })


@login_required
def buy_tokens(request):
    org = request.user.organization
    if not org:
        return redirect('accounts:register')
    plans = TokenPlan.objects.filter(is_active=True).order_by('price')
    stripe_public = PlatformConfig.get('stripe_public_key')
    stripe_enabled = bool(PlatformConfig.get('stripe_secret_key'))
    return render(request, 'dashboard/buy_tokens.html', {
        'org': org,
        'plans': plans,
        'stripe_public': stripe_public,
        'stripe_enabled': stripe_enabled,
    })


@login_required
@require_POST
def create_checkout_session(request, plan_pk):
    """Create a Stripe Checkout Session for token purchase."""
    import stripe as stripe_lib
    from django.conf import settings as django_settings

    org = request.user.organization
    if not org:
        return JsonResponse({'error': 'No organization'}, status=400)

    plan = get_object_or_404(TokenPlan, pk=plan_pk, is_active=True)
    secret_key = PlatformConfig.get('stripe_secret_key', django_settings.STRIPE_SECRET_KEY)
    if not secret_key:
        messages.error(request, "Payment is not configured yet. Please contact support.")
        return redirect('dashboard:buy_tokens')

    stripe_lib.api_key = secret_key
    success_url = request.build_absolute_uri(f'/dashboard/tokens/success/?session_id={{CHECKOUT_SESSION_ID}}&plan={plan.pk}')
    cancel_url = request.build_absolute_uri('/dashboard/tokens/buy/')

    try:
        session = stripe_lib.checkout.Session.create(
            payment_method_types=['card'],
            line_items=[{
                'price_data': {
                    'currency': 'inr',
                    'product_data': {
                        'name': f'{plan.name} — {plan.tokens_included} Tokens',
                        'description': f'Hiretalent AI token pack for {org.name}',
                    },
                    'unit_amount': int(float(plan.price) * 100),
                },
                'quantity': 1,
            }],
            mode='payment',
            success_url=success_url,
            cancel_url=cancel_url,
            metadata={
                'org_id': str(org.pk),
                'plan_id': str(plan.pk),
                'user_id': str(request.user.pk),
            },
            customer_email=org.billing_email or request.user.email,
        )
        return redirect(session.url, status_code=303)
    except Exception as e:
        messages.error(request, f"Payment error: {str(e)}")
        return redirect('dashboard:buy_tokens')


@login_required
def payment_success(request):
    """Handle successful Stripe payment redirect."""
    import stripe as stripe_lib
    from django.conf import settings as django_settings

    session_id = request.GET.get('session_id', '')
    plan_pk = request.GET.get('plan', '')
    org = request.user.organization

    if session_id and org and plan_pk:
        secret_key = PlatformConfig.get('stripe_secret_key', django_settings.STRIPE_SECRET_KEY)
        if secret_key:
            try:
                stripe_lib.api_key = secret_key
                session = stripe_lib.checkout.Session.retrieve(session_id)
                if session.payment_status == 'paid':
                    plan = TokenPlan.objects.get(pk=int(plan_pk))
                    # Idempotency: check if we already processed this session
                    already = TokenTransaction.objects.filter(notes__contains=session_id).exists()
                    if not already:
                        org.add_tokens(plan.tokens_included, reason=f'Stripe purchase {session_id}', user=request.user)
                        messages.success(request, f"Payment successful! {plan.tokens_included} tokens added to your account.")
                    else:
                        messages.info(request, "Tokens already added for this payment.")
            except Exception:
                messages.warning(request, "Payment processed. Tokens will be added shortly.")

    return render(request, 'dashboard/payment_success.html', {'org': org})


from django.views.decorators.csrf import csrf_exempt

@csrf_exempt
def stripe_webhook(request):
    """Handle Stripe webhooks for async payment confirmation."""
    import stripe as stripe_lib
    from django.conf import settings as django_settings
    import json as json_mod

    payload = request.body
    sig_header = request.META.get('HTTP_STRIPE_SIGNATURE', '')
    webhook_secret = PlatformConfig.get('stripe_webhook_secret', django_settings.STRIPE_WEBHOOK_SECRET)

    if not webhook_secret:
        return HttpResponse(status=400)

    stripe_lib.api_key = PlatformConfig.get('stripe_secret_key', django_settings.STRIPE_SECRET_KEY)

    try:
        event = stripe_lib.Webhook.construct_event(payload, sig_header, webhook_secret)
    except (ValueError, stripe_lib.error.SignatureVerificationError):
        return HttpResponse(status=400)

    if event['type'] == 'checkout.session.completed':
        session = event['data']['object']
        if session.get('payment_status') == 'paid':
            meta = session.get('metadata', {})
            org_id = meta.get('org_id')
            plan_id = meta.get('plan_id')
            user_id = meta.get('user_id')
            session_id = session.get('id', '')
            try:
                org = Organization.objects.get(pk=int(org_id))
                plan = TokenPlan.objects.get(pk=int(plan_id))
                already = TokenTransaction.objects.filter(notes__contains=session_id).exists()
                if not already:
                    user = CustomUser.objects.filter(pk=int(user_id)).first() if user_id else None
                    org.add_tokens(plan.tokens_included, reason=f'Stripe purchase {session_id}', user=user)
            except Exception:
                pass

    return HttpResponse(status=200)


@staff_member_required
def all_orgs(request):
    from apps.accounts.models import OrgAddOn
    orgs = Organization.objects.all().prefetch_related('members', 'jobs', 'addons').order_by('-created_at')
    pending_requests = OrgAddOn.objects.filter(
        request_status__in=['REQUESTED', 'PENDING_PAYMENT'], is_enabled=False
    ).select_related('organization', 'activated_by').order_by('-activated_at')
    return render(request, 'dashboard/all_orgs.html', {
        'orgs': orgs,
        'pending_requests': pending_requests,
        'addon_choices': OrgAddOn.ADD_ON_CHOICES,
    })


@staff_member_required
@require_POST
def grant_tokens(request, org_pk):
    org = get_object_or_404(Organization, pk=org_pk)
    try:
        amount = int(request.POST.get('amount', 0))
        if amount > 0:
            org.token_balance += amount
            org.save(update_fields=['token_balance'])
            TokenTransaction.objects.create(
                organization=org,
                action='MANUAL_GRANT',
                tokens_used=-amount, # Negate for grant to keep logic clean or if 0 doesn't affect
                performed_by=request.user,
                notes="Admin grant"
            )
            messages.success(request, f"Granted {amount} tokens to {org.name}.")
        else:
            messages.error(request, "Amount must be greater than 0.")
    except (ValueError, TypeError):
        messages.error(request, "Invalid amount.")
    return redirect('dashboard:all_orgs')


@staff_member_required
@require_POST
def grant_addon(request, org_pk):
    from apps.accounts.models import OrgAddOn
    org = get_object_or_404(Organization, pk=org_pk)
    addon_type = request.POST.get('addon_type')
    action = request.POST.get('action') # 'enable' or 'disable'
    
    if addon_type in dict(OrgAddOn.ADD_ON_CHOICES):
        addon, created = OrgAddOn.objects.get_or_create(
            organization=org, 
            addon_type=addon_type,
            defaults={'is_enabled': False}
        )
        if action == 'enable':
            addon.is_enabled = True
            addon.activated_by = request.user
            addon.save()
            messages.success(request, f"Enabled {addon.get_addon_type_display()} for {org.name}.")
        elif action == 'disable':
            addon.is_enabled = False
            addon.save()
            messages.warning(request, f"Disabled {addon.get_addon_type_display()} for {org.name}.")
    else:
        messages.error(request, "Invalid add-on type.")

    return redirect(request.META.get('HTTP_REFERER') or 'dashboard:all_orgs')

@staff_member_required
@require_POST
def toggle_org_status(request, pk):
    from apps.accounts.models import Organization
    org = get_object_or_404(Organization, pk=pk)
    org.is_active = not org.is_active
    org.save()
    status = "activated" if org.is_active else "suspended"
    messages.success(request, f"Organization {org.name} has been {status}.")
    return redirect(request.META.get('HTTP_REFERER', 'dashboard:home'))


@staff_member_required
@require_POST
def grant_tokens_admin(request, pk):
    from apps.accounts.models import Organization
    org = get_object_or_404(Organization, pk=pk)
    try:
        amount = int(request.POST.get('amount', 0))
    except ValueError:
        amount = 0
    reason = request.POST.get('reason', 'Admin Grant')
    
    if amount > 0:
        org.add_tokens(amount, reason)
        messages.success(request, f"Successfully granted {amount} tokens to {org.name}. Reason: {reason}")
    elif amount < 0:
        org.deduct_tokens(abs(amount), reason)
        messages.success(request, f"Successfully deducted {abs(amount)} tokens from {org.name}. Reason: {reason}")
        
    return redirect(request.META.get('HTTP_REFERER', 'dashboard:home'))


@staff_member_required
def platform_config(request):
    """Super Admin: View and update platform configuration (persisted in DB)."""
    from django.conf import settings

    # Read token costs — DB overrides settings.py
    default_costs = settings.TOKEN_COSTS.copy()
    token_costs = {
        k: PlatformConfig.get_int(f'token_cost_{k.lower()}', default_costs.get(k, 0))
        for k in default_costs
    }
    free_plan_tokens = PlatformConfig.get_int('free_plan_tokens', getattr(settings, 'FREE_PLAN_TOKENS', 200))

    # Stripe config (never show secret key in full)
    stripe_public = PlatformConfig.get('stripe_public_key', settings.STRIPE_PUBLIC_KEY)
    stripe_secret_masked = '••••••••' + PlatformConfig.get('stripe_secret_key', settings.STRIPE_SECRET_KEY)[-4:] if PlatformConfig.get('stripe_secret_key', settings.STRIPE_SECRET_KEY) else ''
    stripe_webhook_masked = '••••••••' + PlatformConfig.get('stripe_webhook_secret', settings.STRIPE_WEBHOOK_SECRET)[-4:] if PlatformConfig.get('stripe_webhook_secret', settings.STRIPE_WEBHOOK_SECRET) else ''
    stripe_enabled = bool(PlatformConfig.get('stripe_secret_key', settings.STRIPE_SECRET_KEY))

    addon_types = [
        {'key': 'JOB_BOARD_POSTING', 'label': 'Job Board Auto-Posting', 'icon': 'send', 'description': 'Auto-publish jobs to LinkedIn, Naukri, Indeed via Webhooks/Zapier.'},
        {'key': 'BULK_SCREENING', 'label': 'Bulk Resume Screening', 'icon': 'scan-face', 'description': 'Screen up to 100 resumes at once with parallel AI processing.'},
        {'key': 'ADVANCED_REPORTS', 'label': 'Advanced Analytics', 'icon': 'bar-chart-3', 'description': 'Pipeline analytics, time-to-hire metrics, and hiring funnel reports.'},
        {'key': 'WHATSAPP_NOTIF', 'label': 'WhatsApp Notifications', 'icon': 'message-circle', 'description': 'Send interview updates and status changes via WhatsApp.'},
        {'key': 'LINKEDIN_LEADS', 'label': 'LinkedIn Lead Extraction', 'icon': 'linkedin', 'description': 'AI-powered LinkedIn profile extraction and lead management.'},
        {'key': 'BULK_EMAIL', 'label': 'Bulk Email Campaigns', 'icon': 'mail', 'description': 'Select multiple candidates and send templated emails in one click.'},
    ]

    if request.method == 'POST':
        section = request.POST.get('section')

        if section == 'token_costs':
            for key in default_costs:
                val = request.POST.get(f'cost_{key}', '')
                try:
                    PlatformConfig.set(f'token_cost_{key.lower()}', int(val))
                except (ValueError, TypeError):
                    pass
            try:
                PlatformConfig.set('free_plan_tokens', int(request.POST.get('free_plan_tokens', free_plan_tokens)))
            except (ValueError, TypeError):
                pass
            messages.success(request, "Token costs saved successfully.")

        elif section == 'stripe':
            pub = request.POST.get('stripe_public_key', '').strip()
            sec = request.POST.get('stripe_secret_key', '').strip()
            wh = request.POST.get('stripe_webhook_secret', '').strip()
            if pub:
                PlatformConfig.set('stripe_public_key', pub)
            if sec and not sec.startswith('•'):
                PlatformConfig.set('stripe_secret_key', sec)
            if wh and not wh.startswith('•'):
                PlatformConfig.set('stripe_webhook_secret', wh)
            messages.success(request, "Stripe settings saved.")

        elif section == 'token_plans':
            # Update or create token plans
            plan_ids = request.POST.getlist('plan_id')
            for pid in plan_ids:
                name = request.POST.get(f'plan_name_{pid}', '').strip()
                tokens = request.POST.get(f'plan_tokens_{pid}', '0')
                price = request.POST.get(f'plan_price_{pid}', '0')
                try:
                    plan = TokenPlan.objects.get(pk=int(pid))
                    plan.name = name
                    plan.tokens_included = int(tokens)
                    plan.price = float(price)
                    plan.save()
                except (TokenPlan.DoesNotExist, ValueError):
                    pass
            # New plan
            new_name = request.POST.get('new_plan_name', '').strip()
            new_tokens = request.POST.get('new_plan_tokens', '0')
            new_price = request.POST.get('new_plan_price', '0')
            if new_name:
                try:
                    TokenPlan.objects.create(name=new_name, tokens_included=int(new_tokens), price=float(new_price))
                except (ValueError, TypeError):
                    pass
            messages.success(request, "Token plans updated.")

        return redirect('dashboard:platform_config')

    token_plans = TokenPlan.objects.filter(is_active=True).order_by('price')

    return render(request, 'dashboard/platform_config.html', {
        'token_costs': token_costs,
        'free_plan_tokens': free_plan_tokens,
        'addon_types': addon_types,
        'stripe_public': stripe_public,
        'stripe_secret_masked': stripe_secret_masked,
        'stripe_webhook_masked': stripe_webhook_masked,
        'stripe_enabled': stripe_enabled,
        'token_plans': token_plans,
    })


@login_required
def interviews_placeholder(request):
    """Placeholder page for upcoming AI Interview feature."""
    return render(request, 'dashboard/interviews_coming_soon.html')


@login_required
def addon_marketplace(request):
    """Org Admin: View available add-ons, purchase or request activations."""
    from apps.accounts.models import OrgAddOn
    org = request.user.organization
    if not org:
        return redirect('accounts:register')

    # Build existing addon records keyed by type
    existing = {a.addon_type: a for a in OrgAddOn.objects.filter(organization=org)}

    ADDON_CATALOG = [
        {
            'key': 'LINKEDIN_LEADS', 'label': 'LinkedIn Lead Extraction',
            'icon': 'linkedin', 'color': '#0EA5E9', 'bg': 'rgba(14,165,233,0.1)',
            'description': 'AI-powered LinkedIn profile extraction. Paste any profile text and get structured data: contact info, skills, experience, and a smart summary. Charged 3 tokens per extraction.',
            'price_inr': 1999, 'price_display': '₹1,999/mo',
            'features': ['AI profile parsing', '3 tokens/extraction', 'Skills & experience extraction', 'Assign to job openings'],
        },
        {
            'key': 'BULK_EMAIL', 'label': 'Bulk Email Campaigns',
            'icon': 'mail', 'color': '#34D399', 'bg': 'rgba(16,185,129,0.1)',
            'description': 'Select multiple candidates and send templated emails in one click. Includes Shortlist, Interview, Rejection, and Offer templates you can fully customise.',
            'price_inr': 2499, 'price_display': '₹2,499/mo',
            'features': ['Bulk candidate emails', '4 built-in templates', 'Custom templates', 'Personalisation variables'],
        },
        {
            'key': 'BULK_SCREENING', 'label': 'Bulk Resume Screening',
            'icon': 'scan-face', 'color': '#22D3EE', 'bg': 'rgba(6,182,212,0.1)',
            'description': 'Upload up to 100 resumes at once and let AI screen them in parallel. Get scored results within minutes.',
            'price_inr': 4999, 'price_display': '₹4,999/mo',
            'features': ['Up to 100 resumes at once', 'Parallel AI scoring', 'Batch shortlisting', 'Priority support'],
        },
        {
            'key': 'ADVANCED_REPORTS', 'label': 'Advanced Analytics',
            'icon': 'bar-chart-3', 'color': '#A78BFA', 'bg': 'rgba(167,139,250,0.1)',
            'description': 'Pipeline conversion analytics, time-to-hire metrics, source tracking, and exportable hiring funnel reports.',
            'price_inr': 2999, 'price_display': '₹2,999/mo',
            'features': ['Conversion funnel charts', 'Time-to-hire trends', 'Source tracking', 'CSV exports'],
        },
        {
            'key': 'WHATSAPP_NOTIF', 'label': 'WhatsApp Notifications',
            'icon': 'message-circle', 'color': '#FCD34D', 'bg': 'rgba(245,158,11,0.1)',
            'description': 'Send interview reminders, status updates, and offer letters directly to candidates via WhatsApp Business API.',
            'price_inr': 1999, 'price_display': '₹1,999/mo',
            'features': ['WhatsApp Business API', 'Auto-reminders', 'Status update messages', 'Template library'],
        },
    ]

    stripe_enabled = bool(PlatformConfig.get('stripe_secret_key'))

    addons_with_status = []
    for addon in ADDON_CATALOG:
        rec = existing.get(addon['key'])
        addon['record'] = rec
        addon['is_active'] = rec.is_enabled if rec else False
        addon['request_status'] = rec.request_status if rec else None
        addon['is_requested'] = rec is not None and not rec.is_enabled
        addons_with_status.append(addon)

    return render(request, 'dashboard/addon_marketplace.html', {
        'addons': addons_with_status,
        'active_addons': [a for a in addons_with_status if a['is_active']],
        'stripe_enabled': stripe_enabled,
        'is_admin': request.user.is_admin,
    })


@login_required
@require_POST
def request_addon(request):
    """Submit an add-on request (manual flow when Stripe not configured)."""
    from apps.accounts.models import OrgAddOn
    org = request.user.organization
    if not org or not request.user.is_admin:
        messages.error(request, "Only org admins can request add-ons.")
        return redirect('dashboard:addon_marketplace')

    addon_key = request.POST.get('addon_key', '')
    valid_keys = dict(OrgAddOn.ADD_ON_CHOICES)
    if addon_key not in valid_keys:
        messages.error(request, "Invalid add-on.")
        return redirect('dashboard:addon_marketplace')

    addon, created = OrgAddOn.objects.get_or_create(
        organization=org, addon_type=addon_key,
        defaults={'is_enabled': False, 'request_status': 'REQUESTED', 'activated_by': request.user}
    )
    if not created and addon.is_enabled:
        messages.info(request, f"{addon.get_addon_type_display()} is already active.")
    elif not created:
        addon.request_status = 'REQUESTED'
        addon.save(update_fields=['request_status'])
        messages.success(request, f"Re-submitted request for {addon.get_addon_type_display()}. Admin will review.")
    else:
        messages.success(request, f"Request submitted for {addon.get_addon_type_display()}. A platform admin will review and activate it.")

    return redirect('dashboard:addon_marketplace')


@login_required
@require_POST
def purchase_addon_checkout(request):
    """Create Stripe Checkout Session for an add-on purchase."""
    import stripe as stripe_lib
    from apps.accounts.models import OrgAddOn

    org = request.user.organization
    if not org or not request.user.is_admin:
        messages.error(request, "Only org admins can purchase add-ons.")
        return redirect('dashboard:addon_marketplace')

    addon_key = request.POST.get('addon_key', '')
    addon_price = int(request.POST.get('addon_price', 0))
    addon_label = request.POST.get('addon_label', addon_key)

    valid_keys = dict(OrgAddOn.ADD_ON_CHOICES)
    if addon_key not in valid_keys:
        messages.error(request, "Invalid add-on.")
        return redirect('dashboard:addon_marketplace')

    secret_key = PlatformConfig.get('stripe_secret_key')
    if not secret_key:
        messages.error(request, "Payment is not configured. Your request has been submitted for manual review.")
        # Fall back to manual request
        OrgAddOn.objects.get_or_create(
            organization=org, addon_type=addon_key,
            defaults={'is_enabled': False, 'request_status': 'REQUESTED', 'activated_by': request.user}
        )
        return redirect('dashboard:addon_marketplace')

    stripe_lib.api_key = secret_key
    success_url = request.build_absolute_uri(
        f'/dashboard/addons/success/?session_id={{CHECKOUT_SESSION_ID}}&addon={addon_key}'
    )
    cancel_url = request.build_absolute_uri('/dashboard/addons/')

    try:
        session = stripe_lib.checkout.Session.create(
            payment_method_types=['card'],
            line_items=[{
                'price_data': {
                    'currency': 'inr',
                    'product_data': {'name': f'{addon_label} — Monthly Subscription'},
                    'unit_amount': addon_price * 100,
                    'recurring': {'interval': 'month'},
                },
                'quantity': 1,
            }],
            mode='subscription',
            success_url=success_url,
            cancel_url=cancel_url,
            metadata={'org_id': str(org.pk), 'addon_key': addon_key, 'user_id': str(request.user.pk)},
            customer_email=org.billing_email or request.user.email,
        )
        # Create pending record
        OrgAddOn.objects.update_or_create(
            organization=org, addon_type=addon_key,
            defaults={
                'is_enabled': False,
                'request_status': 'PENDING_PAYMENT',
                'activated_by': request.user,
                'stripe_session_id': session.id,
                'price_paid': addon_price,
            }
        )
        return redirect(session.url, status_code=303)
    except Exception as e:
        messages.error(request, f"Payment error: {str(e)}")
        return redirect('dashboard:addon_marketplace')


@login_required
def addon_payment_success(request):
    """Handle successful add-on Stripe payment."""
    import stripe as stripe_lib

    session_id = request.GET.get('session_id', '')
    addon_key = request.GET.get('addon', '')
    org = request.user.organization

    if session_id and org and addon_key:
        secret_key = PlatformConfig.get('stripe_secret_key')
        if secret_key:
            try:
                stripe_lib.api_key = secret_key
                session = stripe_lib.checkout.Session.retrieve(session_id)
                if session.payment_status in ('paid', 'no_payment_required'):
                    from apps.accounts.models import OrgAddOn
                    OrgAddOn.objects.update_or_create(
                        organization=org, addon_type=addon_key,
                        defaults={
                            'is_enabled': True,
                            'request_status': 'ACTIVE',
                            'activated_by': request.user,
                            'stripe_session_id': session_id,
                        }
                    )
                    messages.success(request, f"Add-on activated successfully! You can now use the feature.")
            except Exception:
                messages.warning(request, "Payment processed. Add-on will be activated shortly.")

    return redirect('dashboard:addon_marketplace')


@staff_member_required
@require_POST
def approve_addon_request(request, org_pk):
    """Super admin: approve or reject an add-on request."""
    from apps.accounts.models import OrgAddOn
    org = get_object_or_404(Organization, pk=org_pk)
    addon_key = request.POST.get('addon_key', '')
    action = request.POST.get('action', '')  # 'approve' or 'reject'

    try:
        addon = OrgAddOn.objects.get(organization=org, addon_type=addon_key)
        if action == 'approve':
            addon.is_enabled = True
            addon.request_status = 'ACTIVE'
            addon.activated_by = request.user
            addon.save()
            messages.success(request, f"Approved {addon.get_addon_type_display()} for {org.name}.")
        elif action == 'reject':
            addon.request_status = 'REJECTED'
            addon.is_enabled = False
            addon.save()
            messages.warning(request, f"Rejected {addon.get_addon_type_display()} request from {org.name}.")
    except OrgAddOn.DoesNotExist:
        messages.error(request, "Add-on request not found.")

    return redirect(request.META.get('HTTP_REFERER', 'dashboard:all_orgs'))


# ─── New Super Admin pages — pricing plans, payments, subs, audit log ────────

@staff_member_required
def admin_pricing_plans(request):
    """Super Admin: list + edit pricing plans (recurring tiers + token packs)."""
    from apps.subscriptions.models import PricingPlan, TokenPlan
    pricing_plans = PricingPlan.objects.order_by('sort_order', 'price')
    token_packs = TokenPlan.objects.order_by('sort_order', 'price')
    return render(request, 'dashboard/admin_pricing.html', {
        'pricing_plans': pricing_plans,
        'token_packs': token_packs,
    })


@staff_member_required
@require_POST
def admin_pricing_archive(request, pk):
    """Soft-delete a pricing plan by toggling is_active (preserves billing history)."""
    from apps.subscriptions.models import PricingPlan
    plan = get_object_or_404(PricingPlan, pk=pk)
    plan.is_active = not plan.is_active
    plan.save(update_fields=['is_active'])
    if plan.is_active:
        messages.success(request, f'Restored plan: {plan.name}')
    else:
        messages.warning(request, f'Archived plan: {plan.name} (existing subscriptions unaffected)')
    return redirect('dashboard:admin_pricing')


@staff_member_required
@require_POST
def admin_pricing_save(request, pk=None):
    """Super Admin: create or update a pricing plan."""
    from apps.subscriptions.models import PricingPlan
    if pk:
        plan = get_object_or_404(PricingPlan, pk=pk)
    else:
        plan = PricingPlan()

    plan.tier = request.POST.get('tier', plan.tier or 'STARTER')
    plan.name = request.POST.get('name', plan.name).strip()
    plan.description = request.POST.get('description', '').strip()
    try:
        plan.price = float(request.POST.get('price') or 0)
        plan.monthly_tokens = int(request.POST.get('monthly_tokens') or 0)
        plan.max_seats = int(request.POST.get('max_seats') or 0)
    except (TypeError, ValueError):
        messages.error(request, 'Invalid numeric input.')
        return redirect('dashboard:admin_pricing')

    plan.interval = request.POST.get('interval', 'month')
    plan.stripe_price_id = request.POST.get('stripe_price_id', '').strip()
    plan.is_active = bool(request.POST.get('is_active'))
    plan.is_recommended = bool(request.POST.get('is_recommended'))

    features_raw = request.POST.get('features', '').strip()
    plan.features = [f.strip() for f in features_raw.split('\n') if f.strip()]
    addons_raw = request.POST.get('included_addons', '').strip()
    plan.included_addons = [a.strip() for a in addons_raw.split(',') if a.strip()]

    plan.save()
    messages.success(request, f'Saved plan: {plan.name}')
    return redirect('dashboard:admin_pricing')


@staff_member_required
def admin_payments(request):
    """Super Admin: all Stripe transactions across all orgs."""
    from apps.subscriptions.models import Payment
    qs = Payment.objects.select_related('organization', 'initiated_by').order_by('-created_at')

    status_filter = request.GET.get('status', '')
    kind_filter = request.GET.get('kind', '')
    if status_filter:
        qs = qs.filter(status=status_filter)
    if kind_filter:
        qs = qs.filter(kind=kind_filter)

    from django.utils import timezone as _tz
    import datetime as _dt
    succeeded = Payment.objects.filter(status='SUCCEEDED')
    revenue_total = succeeded.aggregate(t=Sum('amount'))['t'] or 0
    revenue_30d = succeeded.filter(
        completed_at__gte=_tz.now() - _dt.timedelta(days=30)
    ).aggregate(t=Sum('amount'))['t'] or 0

    stats = {
        'total_payments': qs.count(),
        'revenue_total': float(revenue_total),
        'revenue_30d': float(revenue_30d),
        'pending_count': Payment.objects.filter(status='PENDING').count(),
        'failed_count': Payment.objects.filter(status='FAILED').count(),
    }
    return render(request, 'dashboard/admin_payments.html', {
        'payments': qs[:200],
        'stats': stats,
        'status_filter': status_filter,
        'kind_filter': kind_filter,
    })


@staff_member_required
def admin_subscriptions(request):
    """Super Admin: all active subscriptions across all orgs."""
    from apps.subscriptions.models import OrgSubscription
    qs = OrgSubscription.objects.select_related('organization', 'pricing_plan').order_by('-start_date')
    status_filter = request.GET.get('status', '')
    if status_filter:
        qs = qs.filter(status=status_filter)

    stats = {
        'total': qs.count(),
        'active': qs.filter(status='ACTIVE').count(),
        'trialing': qs.filter(status='TRIALING').count(),
        'canceled': qs.filter(status='CANCELED').count(),
        'past_due': qs.filter(status='PAST_DUE').count(),
    }
    return render(request, 'dashboard/admin_subscriptions.html', {
        'subscriptions': qs[:200],
        'stats': stats,
        'status_filter': status_filter,
    })


@staff_member_required
def admin_audit_log(request):
    """Super Admin: unified chronological feed across token txns, impersonations, refunds."""
    from .models import ImpersonationLog
    from apps.subscriptions.models import Payment

    org_filter = (request.GET.get('org') or '').strip()
    type_filter = (request.GET.get('type') or '').strip()  # token|impersonation|refund|''

    events = []

    if type_filter in ('', 'token'):
        tq = TokenTransaction.objects.select_related('organization', 'performed_by')
        if org_filter:
            tq = tq.filter(organization__name__icontains=org_filter)
        for t in tq.order_by('-created_at')[:200]:
            is_grant = t.tokens_used < 0
            events.append({
                'time': t.created_at,
                'type': 'TOKEN',
                'icon': 'gift' if is_grant else 'zap',
                'color': '#34D399' if is_grant else '#FB7185',
                'org': t.organization,
                'actor': t.performed_by,
                'title': t.get_action_display(),
                'detail': f"{'+' if is_grant else '−'}{abs(t.tokens_used)} tokens" + (f" · {t.notes}" if t.notes else ''),
            })

    if type_filter in ('', 'impersonation'):
        iq = ImpersonationLog.objects.select_related('staff', 'target', 'organization')
        if org_filter:
            iq = iq.filter(organization__name__icontains=org_filter)
        for i in iq.order_by('-started_at')[:100]:
            target_name = i.target.get_full_name() or i.target.username if i.target else '(deleted)'
            duration = ''
            if i.ended_at:
                mins = int((i.ended_at - i.started_at).total_seconds() // 60)
                duration = f" · {mins} min session"
            events.append({
                'time': i.started_at,
                'type': 'IMPERSONATION',
                'icon': 'key-round',
                'color': '#FCD34D',
                'org': i.organization,
                'actor': i.staff,
                'title': f"Impersonated {target_name}",
                'detail': (i.reason or 'no reason given') + duration,
            })

    if type_filter in ('', 'refund'):
        pq = Payment.objects.filter(kind='REFUND').select_related('organization', 'initiated_by')
        if org_filter:
            pq = pq.filter(organization__name__icontains=org_filter)
        for p in pq.order_by('-created_at')[:100]:
            events.append({
                'time': p.created_at,
                'type': 'REFUND',
                'icon': 'rotate-ccw',
                'color': '#A78BFA',
                'org': p.organization,
                'actor': p.initiated_by,
                'title': f"Refund ${p.amount}",
                'detail': p.description or '—',
            })

    events.sort(key=lambda e: e['time'], reverse=True)
    events = events[:300]

    return render(request, 'dashboard/admin_audit_log.html', {
        'events': events,
        'type_filter': type_filter,
        'org_filter': org_filter,
        'type_counts': {
            'TOKEN': sum(1 for e in events if e['type'] == 'TOKEN'),
            'IMPERSONATION': sum(1 for e in events if e['type'] == 'IMPERSONATION'),
            'REFUND': sum(1 for e in events if e['type'] == 'REFUND'),
        },
    })


# ═══════════════════════════════════════════════════════════════════════════════
# REDESIGNED SUPER ADMIN — Command Center, Org 360, System Health,
# Impersonation, Notes, Announcements, Tabbed Config
# ═══════════════════════════════════════════════════════════════════════════════

@staff_member_required
def command_center(request):
    """Super Admin home — action-oriented morning briefing."""
    from apps.accounts.models import Organization, CustomUser, OrgAddOn
    from apps.subscriptions.models import Payment, OrgSubscription, PricingPlan
    from django.utils import timezone as _tz
    import datetime as _dt
    now = _tz.now()
    today = now.date()
    yesterday = today - _dt.timedelta(days=1)
    last_week = now - _dt.timedelta(days=7)

    # ── Revenue ──
    succeeded = Payment.objects.filter(status='SUCCEEDED')
    today_revenue = succeeded.filter(completed_at__date=today).aggregate(t=Sum('amount'))['t'] or 0
    yesterday_revenue = succeeded.filter(completed_at__date=yesterday).aggregate(t=Sum('amount'))['t'] or 0
    week_revenue = succeeded.filter(completed_at__gte=last_week).aggregate(t=Sum('amount'))['t'] or 0
    all_time_revenue = succeeded.aggregate(t=Sum('amount'))['t'] or 0

    # MRR = sum of active monthly subs' prices (annual → /12)
    active_subs = OrgSubscription.objects.filter(status__in=['ACTIVE', 'TRIALING'], pricing_plan__isnull=False).select_related('pricing_plan')
    mrr = 0
    for s in active_subs:
        if s.pricing_plan.interval == 'year':
            mrr += float(s.pricing_plan.price) / 12
        else:
            mrr += float(s.pricing_plan.price)

    # ── Action Queue ──
    failed_payments = Payment.objects.filter(status='FAILED').select_related('organization')[:5]
    pending_addons = OrgAddOn.objects.filter(request_status='REQUESTED').select_related('organization')[:5]
    low_token_orgs = Organization.objects.filter(token_balance__lt=20, is_active=True).order_by('token_balance')[:5]
    ending_trials = OrgSubscription.objects.filter(
        status='TRIALING', trial_ends_at__lte=now + _dt.timedelta(days=3), trial_ends_at__gte=now,
    ).select_related('organization', 'pricing_plan')[:5]

    action_count = failed_payments.count() + pending_addons.count() + low_token_orgs.count() + ending_trials.count()

    # ── Live Activity Feed ── (merge recent payments, signups, big token spends)
    recent_payments = list(Payment.objects.select_related('organization').order_by('-created_at')[:8])
    recent_signups = list(Organization.objects.order_by('-created_at')[:5])
    big_spends = list(TokenTransaction.objects.filter(tokens_used__gte=10).select_related('organization').order_by('-created_at')[:8])

    activity = []
    for p in recent_payments:
        activity.append({
            'time': p.created_at, 'icon': 'credit-card',
            'color': '#34D399' if p.status == 'SUCCEEDED' else ('#FB7185' if p.status == 'FAILED' else '#FCD34D'),
            'org': p.organization, 'org_id': p.organization.id,
            'label': f"Payment {p.get_status_display().lower()} — ${p.amount} {p.get_kind_display()}",
        })
    for o in recent_signups:
        activity.append({
            'time': o.created_at, 'icon': 'user-plus', 'color': '#818CF8',
            'org': o, 'org_id': o.id,
            'label': f"New org signup: {o.name}",
        })
    for t in big_spends:
        activity.append({
            'time': t.created_at, 'icon': 'zap', 'color': '#FCD34D',
            'org': t.organization, 'org_id': t.organization.id,
            'label': f"{t.get_action_display()} — {t.tokens_used} tokens",
        })
    activity.sort(key=lambda x: x['time'], reverse=True)
    activity = activity[:20]

    # ── KPIs ──
    kpis = {
        'mrr': round(mrr, 2),
        'today_revenue': float(today_revenue),
        'yesterday_revenue': float(yesterday_revenue),
        'revenue_delta': (float(today_revenue) - float(yesterday_revenue)),
        'all_time_revenue': float(all_time_revenue),
        'week_revenue': float(week_revenue),
        'active_orgs': Organization.objects.filter(is_active=True).count(),
        'total_orgs': Organization.objects.count(),
        'total_users': CustomUser.objects.count(),
        'orgs_today': Organization.objects.filter(created_at__date=today).count(),
        'orgs_week': Organization.objects.filter(created_at__gte=last_week).count(),
        'active_subscriptions': active_subs.count(),
        'action_count': action_count,
    }

    return render(request, 'dashboard/sa_command_center.html', {
        'kpis': kpis,
        'failed_payments': failed_payments,
        'pending_addons': pending_addons,
        'low_token_orgs': low_token_orgs,
        'ending_trials': ending_trials,
        'activity': activity,
    })


@staff_member_required
def org_admin_detail(request, pk):
    """Super Admin: Customer 360 view of a single organization."""
    from apps.accounts.models import Organization, CustomUser, OrgAddOn
    from apps.subscriptions.models import Payment, OrgSubscription
    from .models import AdminNote
    org = get_object_or_404(Organization, pk=pk)

    members = org.members.order_by('-date_joined')
    payments = org.payments.order_by('-created_at')[:50] if hasattr(org, 'payments') else []
    txns = TokenTransaction.objects.filter(organization=org).order_by('-created_at')[:50]
    active_sub = org.subscriptions.filter(is_active=True).select_related('pricing_plan').first()
    existing_addons = {a.addon_type: a for a in org.addons.all()}
    addon_catalog = [
        {
            'key': key, 'label': label,
            'record': existing_addons.get(key),
            'is_enabled': bool(existing_addons.get(key) and existing_addons[key].is_enabled),
            'request_status': existing_addons[key].request_status if existing_addons.get(key) else None,
        }
        for key, label in OrgAddOn.ADD_ON_CHOICES
    ]
    addons = list(existing_addons.values())
    notes = AdminNote.objects.filter(organization=org).select_related('author')

    # KPIs for this org
    from apps.hiring.models import Job, Application
    from apps.interviews.models import InterviewSession
    from apps.aptitude.models import AptitudeTest
    total_spent = (Payment.objects.filter(organization=org, status='SUCCEEDED').aggregate(t=Sum('amount'))['t'] or 0)
    tokens_used = TokenTransaction.objects.filter(organization=org, tokens_used__gt=0).aggregate(t=Sum('tokens_used'))['t'] or 0

    kpis = {
        'total_spent': float(total_spent),
        'tokens_used': tokens_used,
        'token_balance': org.token_balance,
        'members': members.count(),
        'jobs': Job.objects.filter(organization=org).count(),
        'applications': Application.objects.filter(job__organization=org).count(),
        'interviews': InterviewSession.objects.filter(application__job__organization=org).count(),
        'aptitude_tests': AptitudeTest.objects.filter(organization=org).count(),
    }

    return render(request, 'dashboard/sa_org_detail.html', {
        'org': org,
        'members': members,
        'payments': payments,
        'txns': txns,
        'active_sub': active_sub,
        'addons': addons,
        'addon_catalog': addon_catalog,
        'notes': notes,
        'kpis': kpis,
    })


@staff_member_required
@require_POST
def org_add_note(request, pk):
    """Add a sticky note to an org."""
    from apps.accounts.models import Organization
    from .models import AdminNote
    org = get_object_or_404(Organization, pk=pk)
    body = (request.POST.get('body') or '').strip()
    if body:
        AdminNote.objects.create(organization=org, author=request.user, body=body, pinned=bool(request.POST.get('pinned')))
        messages.success(request, 'Note added.')
    return redirect('dashboard:sa_org_detail', pk=org.pk)


@staff_member_required
@require_POST
def org_delete_note(request, pk, note_pk):
    from .models import AdminNote
    note = get_object_or_404(AdminNote, pk=note_pk, organization_id=pk)
    note.delete()
    return redirect('dashboard:sa_org_detail', pk=pk)


@staff_member_required
@require_POST
def org_comp_tokens(request, pk):
    """Grant complimentary tokens to an org with a required reason."""
    from apps.accounts.models import Organization
    org = get_object_or_404(Organization, pk=pk)
    try:
        amount = int(request.POST.get('amount') or 0)
    except (TypeError, ValueError):
        amount = 0
    reason = (request.POST.get('reason') or '').strip()
    if amount <= 0 or not reason:
        messages.error(request, 'Amount and reason are required.')
    else:
        org.add_tokens(amount, reason=f'COMP by {request.user.username}: {reason}', user=request.user)
        messages.success(request, f'Granted {amount} tokens to {org.name}.')
    return redirect('dashboard:sa_org_detail', pk=org.pk)


@staff_member_required
@require_POST
def org_refund_payment(request, pk, payment_pk):
    """Refund a Stripe payment + record the refund."""
    from apps.subscriptions.models import Payment
    from apps.subscriptions import stripe_service
    payment = get_object_or_404(Payment, pk=payment_pk, organization_id=pk)
    if payment.status != 'SUCCEEDED':
        messages.error(request, 'Only succeeded payments can be refunded.')
        return redirect('dashboard:sa_org_detail', pk=pk)
    try:
        if stripe_service.configure_stripe() and payment.stripe_payment_intent_id:
            import stripe
            stripe.Refund.create(payment_intent=payment.stripe_payment_intent_id)
        payment.status = 'REFUNDED'
        payment.save(update_fields=['status'])
        Payment.objects.create(
            organization=payment.organization, kind='REFUND', status='SUCCEEDED',
            amount=payment.amount, currency=payment.currency,
            description=f'Refund of payment #{payment.pk}', initiated_by=request.user,
            completed_at=timezone.now(),
        )
        messages.success(request, f'Refunded ${payment.amount}.')
    except Exception as e:
        messages.error(request, f'Refund failed: {e}')
    return redirect('dashboard:sa_org_detail', pk=pk)


@staff_member_required
@require_POST
def impersonate_user(request, user_pk):
    """Log in as another user for support. Records the action."""
    from django.contrib.auth import login
    from apps.accounts.models import CustomUser
    from .models import ImpersonationLog
    if not request.user.is_superuser:
        return HttpResponse('Only superusers can impersonate', status=403)
    target = get_object_or_404(CustomUser, pk=user_pk)
    request.session['impersonator_id'] = request.user.id
    log = ImpersonationLog.objects.create(
        staff=request.user, target=target, organization=target.organization,
        reason=request.POST.get('reason', '')[:255],
        ip_address=request.META.get('REMOTE_ADDR'),
    )
    request.session['impersonation_log_id'] = log.id
    login(request, target, backend='django.contrib.auth.backends.ModelBackend')
    messages.info(request, f'You are now impersonating {target.get_full_name() or target.username}. Use the banner to exit.')
    return redirect('dashboard:home')


@login_required
def stop_impersonation(request):
    """Return to the original staff user."""
    from django.contrib.auth import login
    from apps.accounts.models import CustomUser
    from .models import ImpersonationLog
    real_id = request.session.pop('impersonator_id', None)
    log_id = request.session.pop('impersonation_log_id', None)
    if real_id:
        real_user = get_object_or_404(CustomUser, pk=real_id)
        if log_id:
            ImpersonationLog.objects.filter(pk=log_id).update(ended_at=timezone.now())
        login(request, real_user, backend='django.contrib.auth.backends.ModelBackend')
        messages.success(request, 'Returned to your staff account.')
    return redirect('dashboard:command_center')


@staff_member_required
def system_health(request):
    """Live connectivity status for Stripe, Groq, Email, DB + recent errors."""
    from apps.subscriptions import stripe_service
    from apps.subscriptions.models import StripeWebhookEvent
    from django.conf import settings
    from django.db import connection
    import datetime as _dt

    checks = []

    # Stripe
    stripe_ok = False
    stripe_msg = 'No key configured'
    if stripe_service.is_stripe_enabled():
        try:
            import stripe
            stripe_service.configure_stripe()
            stripe.Balance.retrieve()
            stripe_ok = True
            stripe_msg = 'Connection OK'
        except Exception as e:
            stripe_msg = f'Error: {str(e)[:80]}'
    last_webhook = StripeWebhookEvent.objects.first()
    checks.append({
        'name': 'Stripe', 'icon': 'credit-card', 'ok': stripe_ok, 'msg': stripe_msg,
        'extra': f'Last webhook: {last_webhook.received_at.strftime("%b %d %H:%M") if last_webhook else "Never"}',
    })

    # Groq
    groq_ok = False
    groq_msg = 'No key configured'
    groq_key = PlatformConfig.get('groq_api_key', getattr(settings, 'GROQ_API_KEY', ''))
    if groq_key:
        try:
            from apps.hiring.ai_services import get_groq_client
            client = get_groq_client()
            client.models.list()
            groq_ok = True
            groq_msg = 'Connection OK'
        except Exception as e:
            groq_msg = f'Error: {str(e)[:80]}'
    # Today's token usage from TokenTransaction
    today_tokens = TokenTransaction.objects.filter(
        created_at__date=timezone.now().date(), tokens_used__gt=0,
    ).aggregate(t=Sum('tokens_used'))['t'] or 0
    checks.append({
        'name': 'Groq AI', 'icon': 'sparkles', 'ok': groq_ok, 'msg': groq_msg,
        'extra': f'Today: {today_tokens} tokens',
    })

    # Email
    email_host = PlatformConfig.get('email_host', getattr(settings, 'EMAIL_HOST', ''))
    email_ok = bool(email_host)
    checks.append({
        'name': 'Email (SMTP)', 'icon': 'mail', 'ok': email_ok,
        'msg': f'Host: {email_host}' if email_ok else 'Not configured',
        'extra': f'From: {getattr(settings, "DEFAULT_FROM_EMAIL", "—")}',
    })

    # Database
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            db_ok = cursor.fetchone()[0] == 1
        from django.db import connection as _conn
        db_msg = f'{_conn.vendor.title()} connected'
    except Exception as e:
        db_ok = False
        db_msg = f'Error: {str(e)[:80]}'
    checks.append({
        'name': 'Database', 'icon': 'database', 'ok': db_ok, 'msg': db_msg,
        'extra': f'Engine: {connection.vendor}',
    })

    # Recent webhook events
    recent_webhooks = StripeWebhookEvent.objects.all()[:10]

    return render(request, 'dashboard/sa_system_health.html', {
        'checks': checks,
        'recent_webhooks': recent_webhooks,
    })


@staff_member_required
def cost_analysis(request):
    """Per-org margin analysis: revenue vs estimated Groq cost."""
    from apps.accounts.models import Organization
    from apps.subscriptions.models import Payment
    # Approximate Groq cost: $0.0000008 per input+output token avg (very rough)
    GROQ_COST_PER_TOKEN_USD = 0.0000008

    rows = []
    for org in Organization.objects.all():
        revenue = Payment.objects.filter(
            organization=org, status='SUCCEEDED',
        ).exclude(kind='REFUND').aggregate(t=Sum('amount'))['t'] or 0
        tokens = TokenTransaction.objects.filter(
            organization=org, tokens_used__gt=0,
        ).aggregate(t=Sum('tokens_used'))['t'] or 0
        # Each platform token roughly represents some Groq tokens spent
        # JD generation ~2000 tokens, screening ~3000, interview ~10000 etc.
        # Use rough multiplier: 1 platform token ≈ 2000 Groq tokens
        groq_tokens_est = tokens * 2000
        groq_cost = groq_tokens_est * GROQ_COST_PER_TOKEN_USD
        margin = float(revenue) - groq_cost
        rows.append({
            'org': org,
            'revenue': float(revenue),
            'tokens': tokens,
            'groq_cost_est': groq_cost,
            'margin': margin,
            'margin_pct': (margin / float(revenue) * 100) if revenue else 0,
        })
    rows.sort(key=lambda r: r['revenue'], reverse=True)

    totals = {
        'revenue': sum(r['revenue'] for r in rows),
        'groq_cost': sum(r['groq_cost_est'] for r in rows),
        'margin': sum(r['margin'] for r in rows),
    }
    return render(request, 'dashboard/sa_cost_analysis.html', {
        'rows': rows[:100],
        'totals': totals,
    })


@staff_member_required
def announcements(request):
    """Manage broadcast announcements visible to all orgs."""
    from .models import Announcement
    items = Announcement.objects.all().select_related('created_by')

    if request.method == 'POST':
        action = request.POST.get('action', 'create')
        if action == 'create':
            Announcement.objects.create(
                title=request.POST.get('title', '').strip() or 'Untitled',
                body=request.POST.get('body', '').strip(),
                level=request.POST.get('level', 'INFO'),
                is_active=bool(request.POST.get('is_active', 'on')),
                created_by=request.user,
            )
            messages.success(request, 'Announcement created.')
        elif action == 'toggle':
            ann = get_object_or_404(Announcement, pk=request.POST.get('id'))
            ann.is_active = not ann.is_active
            ann.save(update_fields=['is_active'])
        elif action == 'delete':
            Announcement.objects.filter(pk=request.POST.get('id')).delete()
            messages.success(request, 'Announcement deleted.')
        return redirect('dashboard:sa_announcements')

    return render(request, 'dashboard/sa_announcements.html', {'announcements': items})


# ─── Marketing Campaigns ──────────────────────────────────────

def _resolve_campaign_audience(campaign):
    """Return a queryset of orgs matching the campaign's audience filter."""
    from apps.accounts.models import Organization
    from apps.subscriptions.models import OrgSubscription
    import datetime as _dt
    qs = Organization.objects.filter(is_active=True)
    if campaign.audience == 'ALL':
        return qs
    if campaign.audience == 'PLAN':
        return qs.filter(subscriptions__is_active=True, subscriptions__pricing_plan__tier=campaign.audience_plan_tier).distinct()
    if campaign.audience == 'NO_PLAN':
        return qs.exclude(subscriptions__is_active=True)
    if campaign.audience == 'TRIALING':
        return qs.filter(subscriptions__status='TRIALING').distinct()
    if campaign.audience == 'LOW_TOKENS':
        return qs.filter(token_balance__lt=50)
    if campaign.audience == 'NEW_SIGNUPS':
        return qs.filter(created_at__gte=timezone.now() - _dt.timedelta(days=30))
    if campaign.audience == 'INACTIVE':
        return qs.filter(members__last_login__lt=timezone.now() - _dt.timedelta(days=30)).distinct()
    return qs


@staff_member_required
def campaigns_list(request):
    """List of marketing campaigns + create form."""
    from .models import MarketingCampaign
    if request.method == 'POST':
        c = MarketingCampaign.objects.create(
            name=request.POST.get('name', '').strip() or 'Untitled Campaign',
            audience=request.POST.get('audience', 'ALL'),
            audience_plan_tier=request.POST.get('audience_plan_tier', ''),
            channel=request.POST.get('channel', 'BOTH'),
            subject=request.POST.get('subject', '').strip(),
            body=request.POST.get('body', '').strip(),
            cta_label=request.POST.get('cta_label', '').strip(),
            cta_url=request.POST.get('cta_url', '').strip(),
            status='DRAFT',
            created_by=request.user,
        )
        # Compute audience size preview
        c.recipient_count = _resolve_campaign_audience(c).count()
        c.save(update_fields=['recipient_count'])
        messages.success(request, f'Campaign "{c.name}" created. Review and click Send when ready.')
        return redirect('dashboard:sa_campaign_detail', pk=c.pk)
    campaigns = MarketingCampaign.objects.select_related('created_by').all()[:50]
    return render(request, 'dashboard/sa_campaigns.html', {
        'campaigns': campaigns,
        'audience_choices': MarketingCampaign.AUDIENCE_CHOICES,
        'channel_choices': MarketingCampaign.CHANNEL_CHOICES,
    })


@staff_member_required
def campaign_detail(request, pk):
    """View / preview / send a campaign."""
    from .models import MarketingCampaign
    c = get_object_or_404(MarketingCampaign, pk=pk)
    audience = _resolve_campaign_audience(c)[:50]
    audience_count = _resolve_campaign_audience(c).count()
    return render(request, 'dashboard/sa_campaign_detail.html', {
        'campaign': c,
        'audience': audience,
        'audience_count': audience_count,
    })


@staff_member_required
@require_POST
def campaign_send(request, pk):
    """Actually dispatch the campaign — sends emails and records deliveries."""
    from .models import MarketingCampaign, CampaignDelivery
    from django.core.mail import EmailMultiAlternatives
    from django.conf import settings as dj_settings
    c = get_object_or_404(MarketingCampaign, pk=pk)
    if c.status not in ('DRAFT', 'SCHEDULED'):
        messages.error(request, f'Campaign is already {c.get_status_display().lower()}.')
        return redirect('dashboard:sa_campaign_detail', pk=pk)

    c.status = 'SENDING'
    c.save(update_fields=['status'])
    audience = _resolve_campaign_audience(c)

    sent = failed = 0
    from_email = getattr(dj_settings, 'DEFAULT_FROM_EMAIL', 'noreply@hiretalent.app')
    body_html = c.body.replace('\n', '<br>')
    if c.cta_label and c.cta_url:
        body_html += f'<p style="margin-top:24px;"><a href="{c.cta_url}" style="display:inline-block;background:#6366F1;color:white;padding:12px 24px;border-radius:8px;text-decoration:none;font-weight:700;">{c.cta_label}</a></p>'

    for org in audience:
        # Send to org admins
        admins = org.members.filter(is_org_admin=True) or org.members.filter(role='ADMIN')
        if not admins.exists():
            admins = org.members.filter(is_active=True)[:1]
        for u in admins:
            if not u.email:
                continue
            delivery, _ = CampaignDelivery.objects.get_or_create(
                campaign=c, organization=org, recipient_email=u.email,
            )
            if c.channel in ('EMAIL', 'BOTH'):
                try:
                    msg = EmailMultiAlternatives(
                        subject=c.subject, body=c.body, from_email=from_email, to=[u.email],
                    )
                    msg.attach_alternative(body_html, 'text/html')
                    msg.send(fail_silently=True)
                    delivery.sent_at = timezone.now()
                    delivery.save()
                    sent += 1
                except Exception as e:
                    delivery.error = str(e)[:500]
                    delivery.save()
                    failed += 1

    c.status = 'SENT'
    c.sent_at = timezone.now()
    c.sent_count = sent
    c.failed_count = failed
    c.recipient_count = audience.count()
    c.save()

    messages.success(request, f'Campaign sent to {sent} recipient(s). {failed} failed.')
    return redirect('dashboard:sa_campaign_detail', pk=pk)


@staff_member_required
def subscription_analytics(request):
    """Reframed Subscriptions page — analytics dashboard with MRR breakdown, churn, distribution."""
    from apps.subscriptions.models import OrgSubscription, PricingPlan
    import datetime as _dt
    now = timezone.now()

    active_subs = OrgSubscription.objects.filter(status__in=['ACTIVE', 'TRIALING'], pricing_plan__isnull=False).select_related('pricing_plan')

    # MRR breakdown by tier
    mrr_by_tier = {}
    count_by_tier = {}
    total_mrr = 0
    for s in active_subs:
        if not s.pricing_plan:
            continue
        monthly_price = float(s.pricing_plan.price) / 12 if s.pricing_plan.interval == 'year' else float(s.pricing_plan.price)
        tier = s.pricing_plan.tier
        mrr_by_tier[tier] = mrr_by_tier.get(tier, 0) + monthly_price
        count_by_tier[tier] = count_by_tier.get(tier, 0) + 1
        total_mrr += monthly_price

    tier_rows = []
    tier_order = ['STARTER', 'PROFESSIONAL', 'BUSINESS', 'ENTERPRISE']
    tier_colors = {'STARTER': '#22D3EE', 'PROFESSIONAL': '#818CF8', 'BUSINESS': '#FCD34D', 'ENTERPRISE': '#FB7185'}
    for tier in tier_order:
        if tier in count_by_tier:
            tier_rows.append({
                'tier': tier, 'name': dict(PricingPlan.TIER_CHOICES).get(tier, tier),
                'count': count_by_tier[tier], 'mrr': mrr_by_tier[tier],
                'pct': (mrr_by_tier[tier] / total_mrr * 100) if total_mrr else 0,
                'color': tier_colors.get(tier, '#94A3B8'),
            })

    # Status distribution
    status_counts = {}
    for s in OrgSubscription.objects.all():
        status_counts[s.status] = status_counts.get(s.status, 0) + 1

    # Churn this month
    canceled_this_month = OrgSubscription.objects.filter(
        status='CANCELED', end_date__gte=now.replace(day=1),
    ).count()
    new_this_month = OrgSubscription.objects.filter(
        start_date__gte=now.replace(day=1), pricing_plan__isnull=False,
    ).count()
    net_change = new_this_month - canceled_this_month

    # Recent churns
    recent_churns = OrgSubscription.objects.filter(
        status='CANCELED',
    ).select_related('organization', 'pricing_plan').order_by('-end_date')[:10]

    # Trial conversion
    converted_trials = OrgSubscription.objects.filter(status='ACTIVE', trial_ends_at__isnull=False).count()
    active_trials = OrgSubscription.objects.filter(status='TRIALING').count()

    return render(request, 'dashboard/sa_subscription_analytics.html', {
        'total_mrr': total_mrr,
        'arr': total_mrr * 12,
        'tier_rows': tier_rows,
        'active_subs_count': active_subs.count(),
        'status_counts': status_counts,
        'new_this_month': new_this_month,
        'canceled_this_month': canceled_this_month,
        'net_change': net_change,
        'recent_churns': recent_churns,
        'active_trials': active_trials,
        'converted_trials': converted_trials,
    })


@staff_member_required
def user_search(request):
    """Cross-org user search."""
    from apps.accounts.models import CustomUser
    q = request.GET.get('q', '').strip()
    users = []
    if q:
        users = CustomUser.objects.filter(
            models.Q(email__icontains=q) | models.Q(username__icontains=q)
            | models.Q(first_name__icontains=q) | models.Q(last_name__icontains=q)
        ).select_related('organization')[:50]
    return render(request, 'dashboard/sa_user_search.html', {'users': users, 'q': q})

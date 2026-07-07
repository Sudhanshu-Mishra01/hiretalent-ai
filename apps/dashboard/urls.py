from django.urls import path
from . import views

app_name = 'dashboard'

urlpatterns = [
    path('', views.home, name='home'),
    path('tokens/', views.token_management, name='token_management'),
    path('tokens/buy/', views.buy_tokens, name='buy_tokens'),
    path('tokens/buy/<int:plan_pk>/checkout/', views.create_checkout_session, name='create_checkout'),
    path('tokens/success/', views.payment_success, name='payment_success'),
    path('tokens/webhook/', views.stripe_webhook, name='stripe_webhook'),
    path('settings/', views.org_settings, name='org_settings'),
    path('addons/', views.addon_marketplace, name='addon_marketplace'),
    path('addons/request/', views.request_addon, name='request_addon'),
    path('addons/purchase/', views.purchase_addon_checkout, name='purchase_addon'),
    path('addons/success/', views.addon_payment_success, name='addon_payment_success'),
    path('interviews/soon/', views.interviews_placeholder, name='interviews_soon'),

    # Superadmin routes
    path('admin/config/', views.platform_config, name='platform_config'),
    path('admin/orgs/', views.all_orgs, name='all_orgs'),
    path('admin/orgs/<int:pk>/grant-tokens/', views.grant_tokens_admin, name='grant_tokens'),
    path('admin/orgs/<int:pk>/toggle-status/', views.toggle_org_status, name='toggle_org_status'),
    path('admin/orgs/<int:org_pk>/addon/', views.grant_addon, name='grant_addon'),
    path('admin/orgs/<int:org_pk>/addon-request/', views.approve_addon_request, name='approve_addon_request'),

    # New superadmin: pricing plans + payments
    path('admin/pricing/', views.admin_pricing_plans, name='admin_pricing'),
    path('admin/pricing/<int:pk>/save/', views.admin_pricing_save, name='admin_pricing_save'),
    path('admin/pricing/<int:pk>/archive/', views.admin_pricing_archive, name='admin_pricing_archive'),
    path('admin/pricing/new/', views.admin_pricing_save, name='admin_pricing_new'),
    path('admin/payments/', views.admin_payments, name='admin_payments'),
    path('admin/subscriptions/', views.admin_subscriptions, name='admin_subscriptions'),
    path('admin/audit-log/', views.admin_audit_log, name='admin_audit_log'),

    # Redesigned super admin
    path('admin/', views.command_center, name='command_center'),
    path('admin/org/<int:pk>/', views.org_admin_detail, name='sa_org_detail'),
    path('admin/org/<int:pk>/note/', views.org_add_note, name='sa_org_add_note'),
    path('admin/org/<int:pk>/note/<int:note_pk>/delete/', views.org_delete_note, name='sa_org_delete_note'),
    path('admin/org/<int:pk>/comp/', views.org_comp_tokens, name='sa_org_comp_tokens'),
    path('admin/org/<int:pk>/refund/<int:payment_pk>/', views.org_refund_payment, name='sa_org_refund'),
    path('admin/user/<int:user_pk>/impersonate/', views.impersonate_user, name='sa_impersonate'),
    path('admin/stop-impersonation/', views.stop_impersonation, name='stop_impersonation'),
    path('admin/users/', views.user_search, name='sa_user_search'),
    path('admin/system-health/', views.system_health, name='sa_system_health'),
    path('admin/cost-analysis/', views.cost_analysis, name='sa_cost_analysis'),
    path('admin/announcements/', views.announcements, name='sa_announcements'),

    # Campaigns
    path('admin/campaigns/', views.campaigns_list, name='sa_campaigns'),
    path('admin/campaigns/<int:pk>/', views.campaign_detail, name='sa_campaign_detail'),
    path('admin/campaigns/<int:pk>/send/', views.campaign_send, name='sa_campaign_send'),

    # Subscription analytics
    path('admin/subscription-analytics/', views.subscription_analytics, name='sa_subscription_analytics'),
]

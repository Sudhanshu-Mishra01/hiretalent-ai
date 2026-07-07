from django.urls import path
from . import views

app_name = 'subscriptions'

urlpatterns = [
    path('pricing/', views.pricing_page, name='pricing'),
    path('checkout/plan/<int:plan_id>/', views.checkout_subscription, name='checkout_subscription'),
    path('checkout/tokens/<int:plan_id>/', views.checkout_token_pack, name='checkout_token_pack'),
    path('billing-portal/', views.billing_portal, name='billing_portal'),
    path('stripe/webhook/', views.stripe_webhook, name='stripe_webhook'),
]

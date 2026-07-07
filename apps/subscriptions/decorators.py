import functools
from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect


def require_tokens(action):
    """Decorator that checks and deducts tokens before executing a view."""
    def decorator(view_func):
        @functools.wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated or not request.user.organization:
                return redirect('accounts:login')
            org = request.user.organization
            cost = settings.TOKEN_COSTS.get(action, 0)
            if not org.has_tokens(cost):
                if request.htmx:
                    from django.http import HttpResponse
                    return HttpResponse(
                        f'<div class="alert alert-error">⚠️ Insufficient tokens. '
                        f'Need {cost} tokens. <a href="/subscriptions/">Upgrade plan</a></div>',
                        status=402
                    )
                messages.error(
                    request,
                    f"Insufficient tokens for {action.replace('_', ' ').title()}. "
                    f"You need {cost} tokens but have {org.token_balance}."
                )
                return redirect('subscriptions:plans')
            # Deduct tokens
            org.deduct_tokens(cost, action, user=request.user)
            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator

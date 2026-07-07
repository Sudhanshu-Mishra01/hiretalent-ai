from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils.text import slugify
from django.conf import settings
from .forms import OrganizationRegistrationForm, CustomLoginForm, InviteEmployeeForm, EditEmployeeForm
from .models import Organization, CustomUser


def landing(request):
    if request.user.is_authenticated:
        return redirect('dashboard:home')
    return render(request, 'landing/index.html')


def register(request):
    if request.user.is_authenticated:
        return redirect('dashboard:home')
    form = OrganizationRegistrationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        # Create org
        slug = slugify(data['org_name'])
        base_slug = slug
        counter = 1
        while Organization.objects.filter(slug=slug).exists():
            slug = f"{base_slug}-{counter}"
            counter += 1
        org = Organization.objects.create(
            name=data['org_name'],
            slug=slug,
            industry=data['industry'],
            size=data['org_size'],
            token_balance=settings.FREE_PLAN_TOKENS,
        )
        # Create admin user
        user = CustomUser.objects.create_user(
            username=data['email'],
            email=data['email'],
            password=data['password1'],
            first_name=data['first_name'],
            last_name=data['last_name'],
            organization=org,
            role='ADMIN',
            is_org_admin=True,
        )
        # Assign free plan
        from apps.subscriptions.models import TokenPlan, OrgSubscription, TokenTransaction
        free_plan, _ = TokenPlan.objects.get_or_create(
            is_free=True,
            defaults={'name': 'Free Starter', 'tokens_included': 200, 'price': 0.00}
        )
        OrgSubscription.objects.create(organization=org, plan=free_plan)
        TokenTransaction.objects.create(
            organization=org, action='PLAN_PURCHASE',
            tokens_used=settings.FREE_PLAN_TOKENS,
            notes='Free starter plan on registration'
        )
        login(request, user)
        messages.success(request, f"Welcome to TalentOS, {user.first_name}! You have {settings.FREE_PLAN_TOKENS} free tokens.")
        return redirect('dashboard:home')
    return render(request, 'accounts/register.html', {'form': form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard:home')
    form = CustomLoginForm(request, data=request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.get_user()
        login(request, user)
        return redirect(request.GET.get('next', 'dashboard:home'))
    return render(request, 'accounts/login.html', {'form': form})


def logout_view(request):
    logout(request)
    return redirect('accounts:landing')


@login_required
def team(request):
    org = request.user.organization
    if not org:
        messages.error(request, "You must belong to an organization to manage your team.")
        return redirect('accounts:register')

    if request.method == 'POST':
        form = InviteEmployeeForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            import secrets, string
            temp_pass = ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(12))
            new_user = CustomUser.objects.create_user(
                username=data['email'],
                email=data['email'],
                password=temp_pass,
                first_name=data.get('first_name', ''),
                last_name=data.get('last_name', ''),
                organization=org,
                role=data.get('role', 'HR'),
            )
            messages.success(request, f"Team member {new_user.get_full_name()} added. Temporary password: {temp_pass}")
            return redirect('accounts:team')
    else:
        form = InviteEmployeeForm()

    members = org.members.all().order_by('role', 'first_name')
    return render(request, 'accounts/team.html', {'members': members, 'form': form})

@login_required
def team_member_edit(request, pk):
    org = request.user.organization
    if request.user.role != 'ADMIN' or not org:
        messages.error(request, "Access denied.")
        return redirect('dashboard:home')
        
    member = get_object_or_404(CustomUser, pk=pk, organization=org)
    if member == request.user:
        messages.error(request, "You cannot edit your own role from here.")
        return redirect('accounts:team')
        
    if request.method == 'POST':
        form = EditEmployeeForm(request.POST, instance=member)
        if form.is_valid():
            form.save()
            messages.success(request, f"Member {member.get_full_name()} updated successfully.")
            return redirect('accounts:team')
    else:
        form = EditEmployeeForm(instance=member)
        
    return render(request, 'accounts/team_member_edit.html', {'form': form, 'member': member})

@login_required
def team_member_delete(request, pk):
    org = request.user.organization
    if request.user.role != 'ADMIN' or not org:
        messages.error(request, "Access denied.")
        return redirect('dashboard:home')
        
    member = get_object_or_404(CustomUser, pk=pk, organization=org)
    if member == request.user:
        messages.error(request, "You cannot delete yourself.")
        return redirect('accounts:team')
        
    if request.method == 'POST':
        name = member.get_full_name()
        member.delete()
        messages.success(request, f"Member {name} removed.")
        return redirect('accounts:team')

    return redirect('accounts:team')


@login_required
def team_member_toggle_perm(request, pk, perm):
    """Toggle a granular permission for a team member (admin only)."""
    org = request.user.organization
    if not request.user.is_admin or not org:
        messages.error(request, 'Access denied.')
        return redirect('accounts:team')

    member = get_object_or_404(CustomUser, pk=pk, organization=org)
    valid_perms = ['can_manage_aptitude_tests']
    if perm not in valid_perms:
        messages.error(request, 'Unknown permission.')
        return redirect('accounts:team')

    if request.method == 'POST':
        new_value = not getattr(member, perm)
        setattr(member, perm, new_value)
        member.save(update_fields=[perm])
        label = perm.replace('_', ' ')
        messages.success(
            request,
            f"{'Granted' if new_value else 'Revoked'} {label} for {member.get_full_name() or member.username}.",
        )
    return redirect('accounts:team')

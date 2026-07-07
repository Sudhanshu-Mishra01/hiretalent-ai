from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from .models import Job, Application, LinkedInLead, EmailTemplate
from .forms import JobForm, ApplicationUploadForm
from .ai_services import generate_jd, screen_resume, extract_linkedin_profile, parse_resume_contact, suggest_skills
from apps.subscriptions.decorators import require_tokens
import json
import io


def extract_resume_text(file_obj):
    """Extract plain text from an uploaded PDF or DOCX resume file."""
    name = getattr(file_obj, 'name', '').lower()
    try:
        if name.endswith('.pdf'):
            from pypdf import PdfReader
            file_obj.seek(0)
            reader = PdfReader(io.BytesIO(file_obj.read()))
            return '\n'.join(page.extract_text() or '' for page in reader.pages).strip()
        elif name.endswith('.docx'):
            from docx import Document
            file_obj.seek(0)
            doc = Document(io.BytesIO(file_obj.read()))
            return '\n'.join(p.text for p in doc.paragraphs).strip()
    except Exception:
        pass
    return ''


@login_required
def job_list(request):
    org = request.user.organization
    if request.user.is_admin:
        jobs = Job.objects.filter(organization=org)
    else:
        jobs = Job.objects.filter(organization=org, created_by=request.user)
    status_filter = request.GET.get('status', '')
    if status_filter:
        jobs = jobs.filter(status=status_filter)
    return render(request, 'hiring/job_list.html', {'jobs': jobs, 'status_filter': status_filter})


@login_required
def job_create(request):
    mode = request.GET.get('mode', 'ai') # Default to AI
    form = JobForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        job = form.save(commit=False)
        job.organization = request.user.organization
        job.created_by = request.user
        job.save()
        messages.success(request, f'Job "{job.title}" created successfully.')
        return redirect('hiring:job_detail', pk=job.pk)
    return render(request, 'hiring/job_form.html', {'form': form, 'action': 'Create', 'mode': mode})


@login_required
def job_detail(request, pk):
    job = get_object_or_404(Job, pk=pk, organization=request.user.organization)
    applications = job.applications.all()
    return render(request, 'hiring/job_detail.html', {'job': job, 'applications': applications})


@login_required
def job_edit(request, pk):
    job = get_object_or_404(Job, pk=pk, organization=request.user.organization)
    form = JobForm(request.POST or None, instance=job)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Job updated successfully.')
        return redirect('hiring:job_detail', pk=job.pk)
    return render(request, 'hiring/job_form.html', {'form': form, 'action': 'Edit', 'job': job})


@login_required
@require_POST
def generate_jd_view(request):
    """API endpoint — generates JD using Groq and returns JSON."""
    from django.conf import settings
    org = request.user.organization
    cost = settings.TOKEN_COSTS.get('JD_GENERATION', 5)
    
    if not org.has_tokens(cost):
        return JsonResponse({'success': False, 'error': f'Insufficient tokens. Need {cost}.'})
        
    data = json.loads(request.body)
    try:
        result = generate_jd(
            title=data.get('title', ''),
            department=data.get('department', ''),
            experience=data.get('experience', ''),
            skills=data.get('skills', []),
            work_type=data.get('work_type', 'HYBRID'),
            additional_context=data.get('context', ''),
        )

        # Normalise list fields → markdown bullet strings for the frontend
        def to_bullets(val):
            if isinstance(val, list):
                return '\n'.join(f'- {item.strip()}' for item in val if item)
            return val or ''

        result['responsibilities'] = to_bullets(result.get('responsibilities'))
        result['requirements'] = to_bullets(result.get('requirements'))
        result['nice_to_have'] = to_bullets(result.get('nice_to_have'))

        # Deduct tokens upon success
        org.deduct_tokens(cost, 'JD_GENERATION', user=request.user)

        return JsonResponse({'success': True, 'data': result})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
def applications(request, job_pk):
    job = get_object_or_404(Job, pk=job_pk, organization=request.user.organization)
    all_apps = job.applications.all()
    status_filter = request.GET.get('status', '')
    apps = all_apps.filter(status=status_filter) if status_filter else all_apps

    stats = {
        'total': all_apps.count(),
        'screened': all_apps.filter(ai_score__isnull=False).count(),
        'shortlisted': all_apps.filter(status='SHORTLISTED').count(),
        'hired': all_apps.filter(status='HIRED').count(),
        'pending_screen': all_apps.filter(ai_score__isnull=True).count(),
    }
    status_counts = {
        s: all_apps.filter(status=s).count()
        for s, _ in Application.STATUS_CHOICES
    }

    # Evaluate queryset and back-fill skill matching for screened candidates
    apps_list = list(apps)
    required_skills = job.skills_required or []

    # Synonym map for semantic fallback matching (old records without AI matched_skills)
    _SYNONYMS = {
        'backend': ['django', 'fastapi', 'flask', 'rest api', 'restapi', 'rest framework', 'api', 'backend', 'node', 'express', 'spring', 'rails', 'web api', 'http', 'server-side', 'server side'],
        'frontend': ['react', 'vue', 'angular', 'html', 'css', 'javascript', 'typescript', 'next.js', 'nextjs', 'svelte', 'ui'],
        'database': ['sql', 'mysql', 'postgresql', 'postgres', 'mongodb', 'redis', 'nosql', 'sqlite', 'oracle', 'dynamodb'],
        'machine learning': ['ml', 'sklearn', 'scikit', 'xgboost', 'lgbm', 'regression', 'classification', 'clustering'],
        'deep learning': ['dl', 'tensorflow', 'pytorch', 'keras', 'neural network', 'cnn', 'rnn', 'lstm', 'transformer'],
        'gen ai': ['generative ai', 'llm', 'gpt', 'openai', 'gemini', 'claude', 'groq', 'rag', 'prompt', 'fine-tun'],
        'agentic ai': ['agentic', 'agent', 'autonomous ai', 'langchain agent', 'langgraph', 'autogen', 'crewai'],
        'langchain': ['langchain', 'lang chain'],
        'langgraph': ['langgraph', 'lang graph'],
        'docker': ['docker', 'container', 'kubernetes', 'k8s'],
        'devops': ['ci/cd', 'cicd', 'jenkins', 'github actions', 'gitlab ci', 'docker', 'kubernetes'],
        'cloud': ['aws', 'azure', 'gcp', 'google cloud', 'heroku', 's3', 'ec2', 'lambda'],
    }

    def _skill_in_corpus(skill, corpus):
        sl = skill.lower().strip()
        if sl in corpus:
            return True
        # Check if any synonym for this skill appears in corpus
        for base, syns in _SYNONYMS.items():
            if sl == base or sl in syns:
                if any(s in corpus for s in syns):
                    return True
        return False

    if required_skills:
        for app in apps_list:
            if not app.ai_feedback:
                continue
            fb = app.ai_feedback
            # Already computed by the new AI prompt — skip
            if fb.get('matched_skills') is not None:
                continue
            # Build a search corpus from resume text + AI feedback text
            corpus = ' '.join([
                app.resume_text or '',
                ' '.join(fb.get('strengths', [])),
                fb.get('summary', ''),
            ]).lower()
            matched, missing = [], []
            for skill in required_skills:
                if _skill_in_corpus(skill, corpus):
                    matched.append(skill)
                else:
                    missing.append(skill)
            # Attach computed data in-memory (not saved to DB)
            app.ai_feedback = {**fb, 'matched_skills': matched, 'missing_skills': missing}

    return render(request, 'hiring/applications.html', {
        'job': job,
        'applications': apps_list,
        'status_filter': status_filter,
        'stats': stats,
        'status_counts': status_counts,
        'status_choices': Application.STATUS_CHOICES,
    })


@login_required
@require_POST
def api_parse_resume(request):
    """Accept an uploaded resume, extract name/email/phone/headline. UX assist — no token cost."""
    f = request.FILES.get('resume')
    if not f:
        return JsonResponse({'error': 'No resume uploaded'}, status=400)
    text = extract_resume_text(f)
    if not text:
        return JsonResponse({
            'name': '', 'email': '', 'phone': '', 'headline': '', 'ai_filled': [],
            'warning': 'Could not extract text from this file. Please fill the fields manually.',
        })
    try:
        data = parse_resume_contact(text)
    except Exception as e:
        return JsonResponse({
            'name': '', 'email': '', 'phone': '', 'headline': '', 'ai_filled': [],
            'warning': f'AI parsing skipped: {str(e)[:80]}',
        })
    return JsonResponse(data)


@login_required
@require_POST
def api_suggest_skills(request):
    """Return AI-suggested relevant skills for a given role. UX assist — no token cost."""
    title = (request.POST.get('title') or '').strip()
    if not title:
        return JsonResponse({'error': 'Job title required'}, status=400)
    department = (request.POST.get('department') or '').strip()
    experience = (request.POST.get('experience') or '').strip()
    try:
        skills = suggest_skills(title, department=department, experience=experience)
    except Exception as e:
        return JsonResponse({'skills': [], 'warning': f'AI suggestion failed: {str(e)[:80]}'})
    return JsonResponse({'skills': skills})


@login_required
@require_POST
def upload_application(request, job_pk):
    from django.db import IntegrityError
    job = get_object_or_404(Job, pk=job_pk, organization=request.user.organization)
    form = ApplicationUploadForm(request.POST, request.FILES)
    if form.is_valid():
        app = form.save(commit=False)
        app.job = job
        email = (app.candidate_email or '').strip().lower()
        # Pre-flight duplicate check — friendlier than letting the DB raise
        if email and Application.objects.filter(job=job, candidate_email__iexact=email).exists():
            messages.warning(
                request,
                f"{email} has already applied to this job. Edit the existing application instead of re-uploading."
            )
            return redirect('hiring:applications', job_pk=job.pk)
        resume_file = request.FILES.get('resume')
        if resume_file:
            app.resume_text = extract_resume_text(resume_file)
        try:
            app.save()
        except IntegrityError:
            # Race condition: someone uploaded the same candidate between our check and save
            messages.warning(
                request,
                f"{app.candidate_name} ({email}) already has an application on this job."
            )
            return redirect('hiring:applications', job_pk=job.pk)
        messages.success(request, f"Application from {app.candidate_name} uploaded successfully.")
        return redirect('hiring:applications', job_pk=job.pk)
    # Redirect back with field-level error messages so the modal can show them
    for field, errors in form.errors.items():
        label = field.replace('_', ' ').title() if field != '__all__' else ''
        for error in errors:
            messages.error(request, f"{label}: {error}" if label else error)
    return redirect('hiring:applications', job_pk=job.pk)


@login_required
@require_POST
def screen_application(request, app_pk):
    """Trigger AI screening for a single application."""
    from apps.subscriptions.decorators import require_tokens
    app = get_object_or_404(Application, pk=app_pk, job__organization=request.user.organization)
    org = request.user.organization
    cost = 2  # TOKEN_COSTS['RESUME_SCREEN']
    if not org.has_tokens(cost):
        messages.error(request, "Insufficient tokens for AI screening.")
        return redirect('hiring:applications', job_pk=app.job.pk)
    try:
        result = screen_resume(
            resume_text=app.resume_text,
            job_description=app.job.description,
            job_requirements=app.job.requirements,
            job_skills=app.job.skills_required,
        )
        app.ai_score = result.get('overall_score', 0)
        app.ai_feedback = result
        app.status = 'SHORTLISTED' if result.get('overall_score', 0) >= 60 else 'APPLIED'
        app.save()
        org.deduct_tokens(cost, 'RESUME_SCREEN', user=request.user)
        messages.success(request, f"Screening complete. Score: {app.ai_score:.0f}/100")
    except Exception as e:
        messages.error(request, f"Screening failed: {str(e)}")
    return redirect('hiring:applications', job_pk=app.job.pk)


@login_required
@require_POST
def delete_application(request, app_pk):
    """Permanently remove a candidate application from the pipeline."""
    app = get_object_or_404(Application, pk=app_pk, job__organization=request.user.organization)
    candidate_name = app.candidate_name
    job_pk = app.job.pk
    app.delete()
    messages.success(request, f"{candidate_name}'s application has been removed.")
    return redirect('hiring:applications', job_pk=job_pk)


@login_required
@require_POST
def update_application_status(request, app_pk):
    """Update the pipeline status of a candidate application."""
    app = get_object_or_404(Application, pk=app_pk, job__organization=request.user.organization)
    valid_statuses = {s[0] for s in Application.STATUS_CHOICES}
    new_status = request.POST.get('status', '')
    if new_status in valid_statuses:
        app.status = new_status
        app.reviewed_by = request.user
        app.save(update_fields=['status', 'reviewed_by', 'updated_at'])
        messages.success(request, f"{app.candidate_name} moved to {app.get_status_display()}.")
    else:
        messages.error(request, "Invalid status.")
    return redirect('hiring:applications', job_pk=app.job.pk)


@login_required
def linkedin_leads(request):
    """List all LinkedIn leads for the org."""
    org = request.user.organization
    if not org:
        return redirect('accounts:register')

    if not org.has_addon('LINKEDIN_LEADS'):
        return render(request, 'hiring/linkedin_leads_locked.html', {})

    status_filter = request.GET.get('status', '')
    leads_qs = LinkedInLead.objects.filter(organization=org)
    if status_filter:
        leads_qs = leads_qs.filter(status=status_filter)

    stats = {
        'total': LinkedInLead.objects.filter(organization=org).count(),
        'extracted': LinkedInLead.objects.filter(organization=org, status='EXTRACTED').count(),
        'pending': LinkedInLead.objects.filter(organization=org, status='PENDING').count(),
        'failed': LinkedInLead.objects.filter(organization=org, status='FAILED').count(),
    }

    jobs = Job.objects.filter(organization=org, status='ACTIVE')

    return render(request, 'hiring/linkedin_leads.html', {
        'leads': leads_qs,
        'stats': stats,
        'jobs': jobs,
        'status_filter': status_filter,
        'token_cost': 3,
    })


@login_required
@require_POST
def submit_linkedin_leads(request):
    """Submit LinkedIn profile text for AI extraction. Charges 3 tokens per lead."""
    from django.conf import settings
    org = request.user.organization
    if not org:
        return redirect('accounts:register')

    if not org.has_addon('LINKEDIN_LEADS'):
        messages.error(request, "LinkedIn Lead Extraction add-on is not active for your organization.")
        return redirect('hiring:linkedin_leads')

    cost_per_lead = settings.TOKEN_COSTS.get('LINKEDIN_EXTRACTION', 3)
    profile_text = request.POST.get('profile_text', '').strip()
    linkedin_url = request.POST.get('linkedin_url', '').strip()
    target_job_id = request.POST.get('target_job', '')

    if not profile_text:
        messages.error(request, "Please paste the LinkedIn profile text.")
        return redirect('hiring:linkedin_leads')

    if not org.has_tokens(cost_per_lead):
        messages.error(request, f"Insufficient tokens. You need {cost_per_lead} tokens per extraction.")
        return redirect('hiring:linkedin_leads')

    target_job = None
    if target_job_id:
        try:
            target_job = Job.objects.get(pk=target_job_id, organization=org)
        except Job.DoesNotExist:
            pass

    lead = LinkedInLead.objects.create(
        organization=org,
        submitted_by=request.user,
        linkedin_url=linkedin_url,
        profile_text=profile_text,
        target_job=target_job,
        status='PENDING',
        tokens_charged=cost_per_lead,
    )

    try:
        result = extract_linkedin_profile(profile_text=profile_text, linkedin_url=linkedin_url)
        lead.name = result.get('name', '')
        lead.title = result.get('title', '')
        lead.company = result.get('company', '')
        lead.location = result.get('location', '')
        lead.email = result.get('email', '')
        lead.phone = result.get('phone', '')
        lead.skills = result.get('skills', [])
        lead.experience_years = result.get('experience_years')
        lead.ai_summary = result.get('summary', '')
        lead.extracted_data = result
        lead.status = 'EXTRACTED'
        lead.save()
        org.deduct_tokens(cost_per_lead, 'LINKEDIN_EXTRACTION', user=request.user)
        messages.success(request, f"Profile extracted: {lead.name or 'Unknown'}. {cost_per_lead} tokens used.")
    except Exception as e:
        lead.status = 'FAILED'
        lead.save()
        messages.error(request, f"Extraction failed: {str(e)}")

    return redirect('hiring:linkedin_leads')


@login_required
def linkedin_lead_detail(request, pk):
    org = request.user.organization
    lead = get_object_or_404(LinkedInLead, pk=pk, organization=org)
    return render(request, 'hiring/linkedin_lead_detail.html', {'lead': lead})


@login_required
@require_POST
def delete_linkedin_lead(request, pk):
    org = request.user.organization
    lead = get_object_or_404(LinkedInLead, pk=pk, organization=org)
    name = lead.name or 'Lead'
    lead.delete()
    messages.success(request, f"{name} removed from leads.")
    return redirect('hiring:linkedin_leads')


# ─── Bulk Email ────────────────────────────────────────────────

@login_required
def email_templates(request):
    """Manage org email templates (CRUD)."""
    org = request.user.organization
    if not org:
        return redirect('accounts:register')

    if not request.user.is_admin:
        messages.error(request, "Only admins can manage email templates.")
        return redirect('dashboard:home')

    if not org.has_addon('BULK_EMAIL'):
        return render(request, 'hiring/bulk_email_locked.html', {})

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'create':
            EmailTemplate.objects.create(
                organization=org,
                created_by=request.user,
                name=request.POST.get('name', '').strip(),
                template_type=request.POST.get('template_type', 'CUSTOM'),
                subject=request.POST.get('subject', '').strip(),
                body=request.POST.get('body', '').strip(),
            )
            messages.success(request, "Email template created.")
        elif action == 'delete':
            pk = request.POST.get('pk')
            EmailTemplate.objects.filter(pk=pk, organization=org).delete()
            messages.success(request, "Template deleted.")
        elif action == 'update':
            pk = request.POST.get('pk')
            tmpl = get_object_or_404(EmailTemplate, pk=pk, organization=org)
            tmpl.name = request.POST.get('name', tmpl.name).strip()
            tmpl.template_type = request.POST.get('template_type', tmpl.template_type)
            tmpl.subject = request.POST.get('subject', tmpl.subject).strip()
            tmpl.body = request.POST.get('body', tmpl.body).strip()
            tmpl.save()
            messages.success(request, "Template updated.")
        return redirect('hiring:email_templates')

    templates = EmailTemplate.objects.filter(organization=org)
    # Seed defaults if none exist
    if not templates.exists():
        _seed_default_templates(org, request.user)
        templates = EmailTemplate.objects.filter(organization=org)

    return render(request, 'hiring/email_templates.html', {
        'templates': templates,
        'type_choices': EmailTemplate.TEMPLATE_TYPE_CHOICES,
    })


def _seed_default_templates(org, user):
    defaults = [
        {
            'name': 'Shortlist Notification',
            'template_type': 'SHORTLIST',
            'subject': 'You\'ve been shortlisted for {job_title} at {company_name}',
            'body': 'Hi {candidate_name},\n\nGreat news! We\'ve reviewed your application for {job_title} and you\'ve been shortlisted for the next stage.\n\nWe\'ll be in touch with further details soon.\n\nBest regards,\n{company_name} Hiring Team',
        },
        {
            'name': 'Interview Invitation',
            'template_type': 'INTERVIEW',
            'subject': 'Interview Invitation — {job_title} at {company_name}',
            'body': 'Hi {candidate_name},\n\nWe\'re pleased to invite you for an interview for the {job_title} role at {company_name}.\n\nPlease reply to confirm your availability.\n\nBest regards,\n{company_name} Hiring Team',
        },
        {
            'name': 'Rejection',
            'template_type': 'REJECTION',
            'subject': 'Application Update — {job_title} at {company_name}',
            'body': 'Hi {candidate_name},\n\nThank you for applying for {job_title} at {company_name}. After careful review, we\'ve decided to proceed with other candidates whose profiles more closely match our current requirements.\n\nWe appreciate your interest and wish you all the best.\n\nBest regards,\n{company_name} Hiring Team',
        },
        {
            'name': 'Offer Letter',
            'template_type': 'OFFER',
            'subject': 'Job Offer — {job_title} at {company_name}',
            'body': 'Hi {candidate_name},\n\nWe\'re thrilled to offer you the position of {job_title} at {company_name}!\n\nPlease reply to this email to confirm your acceptance. We\'ll follow up with the formal offer letter.\n\nWelcome to the team!\n\n{company_name} Hiring Team',
        },
    ]
    for d in defaults:
        EmailTemplate.objects.get_or_create(
            organization=org, template_type=d['template_type'],
            defaults={**d, 'created_by': user, 'is_default': True}
        )


@login_required
@require_POST
def bulk_email_send(request, job_pk):
    """Send bulk email to selected candidates."""
    from django.core.mail import send_mail
    from django.conf import settings as django_settings

    org = request.user.organization
    job = get_object_or_404(Job, pk=job_pk, organization=org)

    if not org.has_addon('BULK_EMAIL'):
        return JsonResponse({'success': False, 'error': 'Bulk Email add-on is not active.'})

    template_id = request.POST.get('template_id')
    app_ids_raw = request.POST.getlist('application_ids')
    custom_subject = request.POST.get('custom_subject', '').strip()
    custom_body = request.POST.get('custom_body', '').strip()

    if not app_ids_raw:
        messages.error(request, "No candidates selected.")
        return redirect('hiring:applications', job_pk=job.pk)

    # Validate application IDs belong to this job
    app_ids = [int(x) for x in app_ids_raw if x.isdigit()]
    selected_apps = Application.objects.filter(pk__in=app_ids, job=job)

    if template_id:
        try:
            tmpl = EmailTemplate.objects.get(pk=template_id, organization=org)
            subject_tpl = tmpl.subject
            body_tpl = tmpl.body
        except EmailTemplate.DoesNotExist:
            messages.error(request, "Email template not found.")
            return redirect('hiring:applications', job_pk=job.pk)
    elif custom_subject and custom_body:
        subject_tpl = custom_subject
        body_tpl = custom_body
    else:
        messages.error(request, "Please select a template or provide subject and body.")
        return redirect('hiring:applications', job_pk=job.pk)

    sent_count = 0
    failed_count = 0
    from_email = getattr(django_settings, 'DEFAULT_FROM_EMAIL', 'noreply@hiretalent.io')

    for app in selected_apps:
        subject = subject_tpl.format(
            candidate_name=app.candidate_name,
            job_title=job.title,
            company_name=org.name,
        )
        body = body_tpl.format(
            candidate_name=app.candidate_name,
            job_title=job.title,
            company_name=org.name,
        )
        try:
            send_mail(subject, body, from_email, [app.candidate_email], fail_silently=False)
            sent_count += 1
        except Exception:
            failed_count += 1

    if sent_count:
        messages.success(request, f"Email sent to {sent_count} candidate{'s' if sent_count > 1 else ''}.")
    if failed_count:
        messages.warning(request, f"{failed_count} email{'s' if failed_count > 1 else ''} failed to send.")

    return redirect('hiring:applications', job_pk=job.pk)


@login_required
def get_email_templates_json(request):
    """Return org's email templates as JSON for the bulk email modal."""
    org = request.user.organization
    if not org or not org.has_addon('BULK_EMAIL'):
        return JsonResponse({'templates': []})
    templates = list(EmailTemplate.objects.filter(organization=org).values(
        'id', 'name', 'template_type', 'subject', 'body'
    ))
    return JsonResponse({'templates': templates})


# ─── Leads Hub ─────────────────────────────────────────────────

@login_required
def leads_hub(request):
    """Leads hub — coming soon landing page."""
    return render(request, 'hiring/leads_hub.html', {})

from django.db import models
from django.conf import settings


class Job(models.Model):
    STATUS_CHOICES = [
        ('DRAFT', 'Draft'),
        ('ACTIVE', 'Active'),
        ('PAUSED', 'Paused'),
        ('CLOSED', 'Closed'),
    ]
    EXPERIENCE_CHOICES = [
        ('0-1', 'Fresher (0-1 yr)'), ('1-3', '1-3 Years'),
        ('3-5', '3-5 Years'), ('5-10', '5-10 Years'), ('10+', '10+ Years'),
    ]
    WORK_TYPE_CHOICES = [
        ('ONSITE', 'On-site'), ('REMOTE', 'Remote'), ('HYBRID', 'Hybrid'),
    ]

    organization = models.ForeignKey(
        'accounts.Organization', on_delete=models.CASCADE, related_name='jobs'
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, related_name='created_jobs'
    )
    title = models.CharField(max_length=255)
    department = models.CharField(max_length=100, blank=True)
    location = models.CharField(max_length=150, blank=True)
    work_type = models.CharField(max_length=20, choices=WORK_TYPE_CHOICES, default='HYBRID')
    experience_required = models.CharField(max_length=10, choices=EXPERIENCE_CHOICES, default='1-3')
    skills_required = models.JSONField(default=list, blank=True)
    description = models.TextField(blank=True)
    responsibilities = models.TextField(blank=True)
    requirements = models.TextField(blank=True)
    nice_to_have = models.TextField(blank=True)
    salary_min = models.IntegerField(null=True, blank=True)
    salary_max = models.IntegerField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')
    ai_generated = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    application_deadline = models.DateField(null=True, blank=True)

    def __str__(self):
        return f"{self.title} @ {self.organization.name}"

    @property
    def application_count(self):
        return self.applications.count()

    @property
    def shortlisted_count(self):
        return self.applications.filter(status='SHORTLISTED').count()

    class Meta:
        ordering = ['-created_at']


class Application(models.Model):
    STATUS_CHOICES = [
        ('APPLIED', 'Applied'),
        ('SCREENING', 'AI Screening'),
        ('SHORTLISTED', 'Shortlisted'),
        ('INTERVIEW_SCHEDULED', 'Interview Scheduled'),
        ('INTERVIEW_DONE', 'Interview Done'),
        ('OFFERED', 'Offered'),
        ('REJECTED', 'Rejected'),
        ('HIRED', 'Hired'),
    ]
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name='applications')
    candidate_name = models.CharField(max_length=255)
    candidate_email = models.EmailField()
    candidate_phone = models.CharField(max_length=20, blank=True)
    resume = models.FileField(upload_to='resumes/%Y/%m/')
    resume_text = models.TextField(blank=True)
    ai_score = models.FloatField(null=True, blank=True)
    ai_feedback = models.JSONField(null=True, blank=True)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='APPLIED')
    applied_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    notes = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='reviewed_applications'
    )

    def __str__(self):
        return f"{self.candidate_name} → {self.job.title}"

    class Meta:
        ordering = ['-ai_score', '-applied_at']
        unique_together = ['job', 'candidate_email']


class LinkedInLead(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('EXTRACTED', 'Extracted'),
        ('FAILED', 'Failed'),
    ]
    organization = models.ForeignKey(
        'accounts.Organization', on_delete=models.CASCADE, related_name='linkedin_leads'
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, related_name='submitted_leads'
    )
    linkedin_url = models.URLField(blank=True)
    profile_text = models.TextField(blank=True, help_text="Paste LinkedIn profile text for AI extraction")
    name = models.CharField(max_length=255, blank=True)
    title = models.CharField(max_length=255, blank=True)
    company = models.CharField(max_length=255, blank=True)
    location = models.CharField(max_length=255, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=50, blank=True)
    skills = models.JSONField(default=list, blank=True)
    experience_years = models.IntegerField(null=True, blank=True)
    ai_summary = models.TextField(blank=True)
    extracted_data = models.JSONField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    target_job = models.ForeignKey(
        Job, on_delete=models.SET_NULL, null=True, blank=True, related_name='linkedin_leads'
    )
    tokens_charged = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.name or self.linkedin_url} — {self.organization.name}"

    class Meta:
        ordering = ['-created_at']


class EmailTemplate(models.Model):
    TEMPLATE_TYPE_CHOICES = [
        ('SHORTLIST',  'Shortlist Notification'),
        ('INTERVIEW',  'Interview Invitation'),
        ('REJECTION',  'Rejection'),
        ('OFFER',      'Offer Letter'),
        ('CUSTOM',     'Custom'),
    ]
    organization = models.ForeignKey(
        'accounts.Organization', on_delete=models.CASCADE, related_name='email_templates'
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    name = models.CharField(max_length=255)
    template_type = models.CharField(max_length=20, choices=TEMPLATE_TYPE_CHOICES, default='CUSTOM')
    subject = models.CharField(max_length=500)
    body = models.TextField(help_text="Use {candidate_name}, {job_title}, {company_name} as placeholders")
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.name} ({self.get_template_type_display()}) — {self.organization.name}"

    class Meta:
        ordering = ['template_type', 'name']

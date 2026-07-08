from django.db import models
from django.conf import settings
from django.utils import timezone
import uuid
import secrets


class InterviewSession(models.Model):
    STATUS_CHOICES = [
        ('SCHEDULED', 'Scheduled'),
        ('IN_PROGRESS', 'In Progress'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled'),
        ('NO_SHOW', 'No Show'),
        ('EXPIRED', 'Expired'),
    ]

    DIFFICULTY_CHOICES = [
        ('EASY', 'Easy'),
        ('MEDIUM', 'Medium'),
        ('HARD', 'Hard'),
    ]

    RECOMMENDATION_CHOICES = [
        ('STRONG_YES', 'Strong Yes'),
        ('YES', 'Yes'),
        ('MAYBE', 'Maybe'),
        ('NO', 'No'),
        ('STRONG_NO', 'Strong No'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    application = models.ForeignKey(
        'hiring.Application', on_delete=models.CASCADE, related_name='interviews'
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True
    )

    # Scheduling
    scheduled_at = models.DateTimeField(null=True, blank=True)
    duration_minutes = models.PositiveIntegerField(default=30)
    difficulty = models.CharField(max_length=10, choices=DIFFICULTY_CHOICES, default='MEDIUM')
    interview_notes = models.TextField(blank=True, help_text='Optional notes from recruiter shown to AI when generating questions')

    # AI-generated content
    questions = models.JSONField(default=list, help_text='Dynamically generated questions — seed + adaptive follow-ups')
    responses = models.JSONField(default=list, help_text='Candidate answers + AI scores per question')
    evaluation = models.JSONField(null=True, blank=True, help_text='Final aggregated AI evaluation')

    # Outcomes
    overall_score = models.FloatField(null=True, blank=True)
    integrity_score = models.FloatField(null=True, blank=True, help_text='100 minus cheating penalty')
    overall_recommendation = models.CharField(max_length=20, blank=True, choices=RECOMMENDATION_CHOICES)

    # State + access
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='SCHEDULED')
    interview_link_token = models.CharField(max_length=64, unique=True, blank=True)
    link_expires_at = models.DateTimeField(null=True, blank=True)
    meeting_started_at = models.DateTimeField(null=True, blank=True)
    meeting_ended_at = models.DateTimeField(null=True, blank=True)

    # Recruiter decision (set after reviewing the report)
    DECISION_CHOICES = [
        ('NEXT_ROUND', 'Move to Next Round'),
        ('REJECT', 'Reject'),
        ('RE_INTERVIEW', 'Request Re-Interview'),
        ('HOLD', 'On Hold'),
    ]
    recruiter_decision = models.CharField(max_length=20, choices=DECISION_CHOICES, blank=True)
    recruiter_notes = models.TextField(blank=True)
    decision_made_at = models.DateTimeField(null=True, blank=True)
    decision_made_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='interview_decisions',
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-scheduled_at', '-created_at']
        indexes = [
            models.Index(fields=['status', 'scheduled_at']),
            models.Index(fields=['interview_link_token']),
        ]

    def __str__(self):
        return f"Interview: {self.application.candidate_name} for {self.application.job.title}"

    def save(self, *args, **kwargs):
        if not self.interview_link_token:
            self.interview_link_token = secrets.token_urlsafe(32)
        if self.scheduled_at and not self.link_expires_at:
            self.link_expires_at = self.scheduled_at + timezone.timedelta(hours=24)
        super().save(*args, **kwargs)

    @property
    def candidate_name(self):
        return self.application.candidate_name

    @property
    def candidate_email(self):
        return self.application.candidate_email

    @property
    def job(self):
        return self.application.job

    @property
    def is_upcoming(self):
        return self.status == 'SCHEDULED' and self.scheduled_at and self.scheduled_at > timezone.now()

    @property
    def is_joinable(self):
        """Candidate can join within ±15 min of scheduled time, and only if status is SCHEDULED or IN_PROGRESS."""
        if self.status not in ('SCHEDULED', 'IN_PROGRESS'):
            return False
        if not self.scheduled_at:
            return False
        now = timezone.now()
        window_start = self.scheduled_at - timezone.timedelta(minutes=15)
        window_end = self.scheduled_at + timezone.timedelta(minutes=self.duration_minutes + 15)
        return window_start <= now <= window_end

    @property
    def time_until_start(self):
        if not self.scheduled_at:
            return None
        delta = self.scheduled_at - timezone.now()
        return delta if delta.total_seconds() > 0 else None


class CheatingEvent(models.Model):
    """High-volume log of suspicious activity during an interview. Populated in Stage 2."""

    EVENT_CHOICES = [
        ('TAB_SWITCH', 'Tab/Window Switch'),
        ('FACE_NOT_DETECTED', 'No Face Detected'),
        ('MULTIPLE_FACES', 'Multiple Faces'),
        ('SUSPICIOUS_GAZE', 'Suspicious Gaze'),
        ('SCREEN_OBSCURED', 'Screen Obscured'),
        ('SCREEN_SHARE_STOPPED', 'Screen Share Stopped'),
        ('UNUSUAL_CURSOR', 'Unusual Cursor Movement'),
        ('SUDDEN_SCREEN_CHANGE', 'Sudden Screen Change'),
        ('OBJECT_DETECTED', 'Suspicious Object Detected'),
    ]

    SEVERITY_CHOICES = [
        ('LOW', 'Low'),
        ('MED', 'Medium'),
        ('HIGH', 'High'),
    ]

    interview = models.ForeignKey(InterviewSession, on_delete=models.CASCADE, related_name='cheating_events')
    timestamp = models.DateTimeField(auto_now_add=True)
    event_type = models.CharField(max_length=30, choices=EVENT_CHOICES)
    severity = models.CharField(max_length=5, choices=SEVERITY_CHOICES, default='LOW')
    screenshot_url = models.URLField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['timestamp']
        indexes = [models.Index(fields=['interview', 'timestamp'])]

    def __str__(self):
        return f"{self.event_type} ({self.severity}) at {self.timestamp:%H:%M:%S}"

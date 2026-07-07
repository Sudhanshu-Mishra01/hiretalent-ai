from django.db import models
from django.conf import settings
from django.utils import timezone
import secrets
import uuid


class AptitudeTest(models.Model):
    """A reusable aptitude test template owned by the organization."""

    DIFFICULTY_CHOICES = [
        ('EASY', 'Easy'),
        ('MEDIUM', 'Medium'),
        ('HARD', 'Hard'),
    ]

    organization = models.ForeignKey(
        'accounts.Organization', on_delete=models.CASCADE, related_name='aptitude_tests'
    )
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    duration_minutes = models.PositiveIntegerField(default=30)
    passing_score = models.PositiveIntegerField(default=60, help_text='Percentage required to pass')
    difficulty = models.CharField(max_length=10, choices=DIFFICULTY_CHOICES, default='MEDIUM')
    shuffle_questions = models.BooleanField(default=False)
    proctor_enabled = models.BooleanField(default=True, help_text='Enable AI proctoring (face/tab/screen monitoring)')
    show_results_immediately = models.BooleanField(default=False, help_text='Show candidate their score on completion')

    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='aptitude_tests_created'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return self.title

    @property
    def question_count(self):
        return self.questions.count()

    @property
    def total_points(self):
        return self.questions.aggregate(s=models.Sum('points'))['s'] or 0

    @property
    def assignment_count(self):
        return self.assignments.count()


class AptitudeQuestion(models.Model):
    TYPE_CHOICES = [
        ('SINGLE_CHOICE', 'Single Choice'),
        ('MULTI_CHOICE', 'Multiple Choice'),
        ('SHORT_TEXT', 'Short Answer'),
        ('NUMBER', 'Numeric Answer'),
    ]

    test = models.ForeignKey(AptitudeTest, on_delete=models.CASCADE, related_name='questions')
    order = models.PositiveIntegerField(default=0)
    question_text = models.TextField()
    question_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default='SINGLE_CHOICE')
    options = models.JSONField(default=list, blank=True, help_text='[{"id": 1, "text": "...", "is_correct": true}]')
    correct_answer = models.TextField(blank=True, help_text='For SHORT_TEXT/NUMBER — the expected answer')
    points = models.PositiveIntegerField(default=1)
    explanation = models.TextField(blank=True, help_text='Shown after submission if results are visible')

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return f"Q{self.order}: {self.question_text[:60]}"

    def is_correct(self, given_answer):
        """Check if a given answer is correct."""
        if self.question_type == 'SINGLE_CHOICE':
            correct_ids = [str(o['id']) for o in self.options if o.get('is_correct')]
            return str(given_answer) in correct_ids
        elif self.question_type == 'MULTI_CHOICE':
            correct_ids = sorted(str(o['id']) for o in self.options if o.get('is_correct'))
            given_ids = sorted(str(x) for x in (given_answer or []))
            return correct_ids == given_ids
        elif self.question_type == 'SHORT_TEXT':
            return (given_answer or '').strip().lower() == (self.correct_answer or '').strip().lower()
        elif self.question_type == 'NUMBER':
            try:
                return float(given_answer) == float(self.correct_answer)
            except (TypeError, ValueError):
                return False
        return False


class AptitudeAssignment(models.Model):
    """A specific test instance sent to one candidate."""

    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('IN_PROGRESS', 'In Progress'),
        ('COMPLETED', 'Completed'),
        ('EXPIRED', 'Expired'),
        ('CANCELLED', 'Cancelled'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    test = models.ForeignKey(AptitudeTest, on_delete=models.CASCADE, related_name='assignments')
    candidate_name = models.CharField(max_length=255)
    candidate_email = models.EmailField()
    application = models.ForeignKey(
        'hiring.Application', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='aptitude_assignments',
    )
    invite_token = models.CharField(max_length=64, unique=True, blank=True)
    deadline = models.DateTimeField(help_text='Candidate must submit by this datetime')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')

    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    # Scoring
    score = models.FloatField(null=True, blank=True, help_text='Percentage')
    correct_count = models.PositiveIntegerField(default=0)
    total_count = models.PositiveIntegerField(default=0)
    points_earned = models.PositiveIntegerField(default=0)
    points_total = models.PositiveIntegerField(default=0)
    integrity_score = models.PositiveIntegerField(default=100, help_text='100 minus proctoring penalty')
    passed = models.BooleanField(null=True, blank=True)

    responses = models.JSONField(default=list, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='aptitude_assignments_sent'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'deadline']),
            models.Index(fields=['invite_token']),
        ]

    def __str__(self):
        return f"{self.candidate_name} — {self.test.title}"

    def save(self, *args, **kwargs):
        if not self.invite_token:
            self.invite_token = secrets.token_urlsafe(32)
        super().save(*args, **kwargs)

    @property
    def is_joinable(self):
        if self.status in ('COMPLETED', 'CANCELLED', 'EXPIRED'):
            return False
        return self.deadline > timezone.now()

    @property
    def time_remaining_to_deadline(self):
        delta = self.deadline - timezone.now()
        return delta if delta.total_seconds() > 0 else None


class AptitudeCheatingEvent(models.Model):
    EVENT_CHOICES = [
        ('TAB_SWITCH', 'Tab/Window Switch'),
        ('FACE_NOT_DETECTED', 'No Face Detected'),
        ('MULTIPLE_FACES', 'Multiple Faces'),
        ('SUSPICIOUS_GAZE', 'Suspicious Gaze'),
        ('SCREEN_SHARE_STOPPED', 'Screen Share Stopped'),
        ('PASTE_DETECTED', 'Paste Attempt'),
        ('COPY_DETECTED', 'Copy Attempt'),
        ('RIGHT_CLICK', 'Right Click'),
        ('DEV_TOOLS', 'Developer Tools'),
    ]
    SEVERITY_CHOICES = [
        ('LOW', 'Low'), ('MED', 'Medium'), ('HIGH', 'High'),
    ]

    assignment = models.ForeignKey(AptitudeAssignment, on_delete=models.CASCADE, related_name='cheating_events')
    timestamp = models.DateTimeField(auto_now_add=True)
    event_type = models.CharField(max_length=30, choices=EVENT_CHOICES)
    severity = models.CharField(max_length=5, choices=SEVERITY_CHOICES, default='LOW')
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['timestamp']
        indexes = [models.Index(fields=['assignment', 'timestamp'])]

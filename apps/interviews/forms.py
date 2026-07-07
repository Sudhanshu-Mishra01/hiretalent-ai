from django import forms
from django.utils import timezone
from .models import InterviewSession


class ScheduleInterviewForm(forms.Form):
    """Schedule an interview for one or more shortlisted candidates."""

    application_ids = forms.CharField(
        widget=forms.HiddenInput,
        help_text='Comma-separated application PKs',
    )
    scheduled_at = forms.DateTimeField(
        widget=forms.DateTimeInput(attrs={'type': 'datetime-local', 'class': 'ghost-input'}),
        help_text='When the interview should start',
    )
    duration_minutes = forms.IntegerField(
        min_value=10, max_value=180, initial=30,
        widget=forms.NumberInput(attrs={'class': 'ghost-input'}),
    )
    difficulty = forms.ChoiceField(
        choices=InterviewSession.DIFFICULTY_CHOICES,
        initial='MEDIUM',
        widget=forms.Select(attrs={'class': 'ghost-input'}),
    )
    interview_notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'rows': 3,
            'class': 'ghost-input',
            'placeholder': 'Optional — focus areas, follow-up themes, anything the AI should weigh extra (e.g. "probe production debugging experience").',
        }),
    )

    def clean_scheduled_at(self):
        value = self.cleaned_data['scheduled_at']
        if value < timezone.now() - timezone.timedelta(minutes=2):
            raise forms.ValidationError('Scheduled time cannot be in the past.')
        return value

    def clean_application_ids(self):
        raw = self.cleaned_data['application_ids'].strip()
        ids = [int(x) for x in raw.split(',') if x.strip().isdigit()]
        if not ids:
            raise forms.ValidationError('Please select at least one candidate.')
        return ids

from django.contrib import admin
from .models import InterviewSession, CheatingEvent


@admin.register(InterviewSession)
class InterviewSessionAdmin(admin.ModelAdmin):
    list_display = ('id', 'candidate_name', 'job', 'scheduled_at', 'difficulty', 'status', 'overall_score')
    list_filter = ('status', 'difficulty')
    search_fields = ('application__candidate_name', 'application__job__title')
    readonly_fields = ('interview_link_token', 'created_at', 'updated_at')


@admin.register(CheatingEvent)
class CheatingEventAdmin(admin.ModelAdmin):
    list_display = ('interview', 'event_type', 'severity', 'timestamp')
    list_filter = ('event_type', 'severity')

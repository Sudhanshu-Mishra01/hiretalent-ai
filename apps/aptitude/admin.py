from django.contrib import admin
from .models import AptitudeTest, AptitudeQuestion, AptitudeAssignment, AptitudeCheatingEvent


class AptitudeQuestionInline(admin.TabularInline):
    model = AptitudeQuestion
    extra = 0


@admin.register(AptitudeTest)
class AptitudeTestAdmin(admin.ModelAdmin):
    list_display = ('title', 'organization', 'duration_minutes', 'passing_score', 'is_active', 'created_at')
    list_filter = ('is_active', 'difficulty', 'organization')
    search_fields = ('title',)
    inlines = [AptitudeQuestionInline]


@admin.register(AptitudeAssignment)
class AptitudeAssignmentAdmin(admin.ModelAdmin):
    list_display = ('candidate_name', 'test', 'status', 'score', 'deadline', 'created_at')
    list_filter = ('status',)
    search_fields = ('candidate_name', 'candidate_email')
    readonly_fields = ('invite_token', 'created_at')


@admin.register(AptitudeCheatingEvent)
class AptitudeCheatingEventAdmin(admin.ModelAdmin):
    list_display = ('assignment', 'event_type', 'severity', 'timestamp')
    list_filter = ('event_type', 'severity')

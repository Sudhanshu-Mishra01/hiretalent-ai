from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from django.http import JsonResponse, HttpResponseBadRequest
from django.utils import timezone
from django.conf import settings
import json
import logging

logger = logging.getLogger(__name__)

from apps.hiring.models import Job, Application
from .models import InterviewSession, CheatingEvent
from .forms import ScheduleInterviewForm
from .services import (
    generate_questions_for_interview,
    generate_next_question,
    send_interview_invite,
    evaluate_single_response,
    aggregate_interview_evaluation,
    transcribe_audio,
)


@login_required
def interview_list(request):
    """Recruiter view of all interviews for their org."""
    org = request.user.organization
    qs = InterviewSession.objects.filter(application__job__organization=org).select_related(
        'application', 'application__job'
    )
    if not request.user.is_admin:
        qs = qs.filter(created_by=request.user)

    status_filter = request.GET.get('status', '')
    if status_filter:
        qs = qs.filter(status=status_filter)

    now = timezone.now()
    completed_qs = qs.filter(status='COMPLETED')
    completed_with_score = completed_qs.exclude(overall_score__isnull=True)

    # Avg score
    avg_score = 0
    if completed_with_score.exists():
        from django.db.models import Avg
        avg_score = completed_with_score.aggregate(Avg('overall_score'))['overall_score__avg'] or 0

    # Top cheating event types
    from django.db.models import Count
    cheating_top = (
        CheatingEvent.objects.filter(interview__application__job__organization=org)
        .values('event_type').annotate(c=Count('id')).order_by('-c')[:3]
    )

    stats = {
        'upcoming': qs.filter(status='SCHEDULED', scheduled_at__gt=now).count(),
        'completed': completed_qs.count(),
        'total': qs.count(),
        'avg_score': round(avg_score, 1) if avg_score else 0,
        'pending_decision': completed_qs.filter(recruiter_decision='').count(),
        'cheating_top': cheating_top,
    }
    return render(request, 'interviews/list.html', {
        'interviews': qs,
        'stats': stats,
        'status_filter': status_filter,
    })


@login_required
def schedule_interview(request, job_pk):
    """Schedule interviews for one or more shortlisted candidates of a job."""
    job = get_object_or_404(Job, pk=job_pk, organization=request.user.organization)
    shortlisted = job.applications.filter(status__in=['SHORTLISTED', 'INTERVIEW_SCHEDULED']).order_by(
        '-ai_score', 'candidate_name'
    )

    if request.method == 'POST':
        form = ScheduleInterviewForm(request.POST)
        if form.is_valid():
            app_ids = form.cleaned_data['application_ids']
            apps_qs = Application.objects.filter(pk__in=app_ids, job=job)

            created_count = 0
            failed_count = 0
            for app in apps_qs:
                try:
                    interview = InterviewSession.objects.create(
                        application=app,
                        created_by=request.user,
                        scheduled_at=form.cleaned_data['scheduled_at'],
                        duration_minutes=form.cleaned_data['duration_minutes'],
                        difficulty=form.cleaned_data['difficulty'],
                        interview_notes=form.cleaned_data['interview_notes'],
                        status='SCHEDULED',
                    )
                    # Pre-generate questions
                    try:
                        interview.questions = generate_questions_for_interview(interview)
                        interview.save(update_fields=['questions'])
                    except Exception as e:
                        logger.error('Question generation failed for interview %s: %s', interview.pk, e)
                        messages.warning(
                            request,
                            f'Interview scheduled but AI question generation failed for {app.candidate_name}. '
                            f'Use "Regenerate Questions" on the detail page before the interview.',
                        )

                    # Send invite (fail-soft)
                    send_interview_invite(interview, request)

                    # Update application status
                    if app.status == 'SHORTLISTED':
                        app.status = 'INTERVIEW_SCHEDULED'
                        app.save(update_fields=['status'])

                    created_count += 1
                except Exception:
                    failed_count += 1

            if created_count:
                messages.success(
                    request,
                    f"Scheduled {created_count} interview{'s' if created_count > 1 else ''}. "
                    f"Invite{'s' if created_count > 1 else ''} sent to candidates."
                )
            if failed_count:
                messages.error(request, f"{failed_count} interview(s) could not be scheduled.")
            return redirect('interviews:list')
    else:
        form = ScheduleInterviewForm()

    return render(request, 'interviews/schedule.html', {
        'form': form,
        'job': job,
        'shortlisted': shortlisted,
    })


@login_required
def interview_detail(request, pk):
    org = request.user.organization
    interview = get_object_or_404(
        InterviewSession.objects.select_related('application', 'application__job'),
        pk=pk, application__job__organization=org,
    )
    return render(request, 'interviews/detail.html', {'interview': interview})


@login_required
@require_POST
def submit_decision(request, pk):
    """Recruiter submits a hiring decision for a completed interview."""
    interview = get_object_or_404(
        InterviewSession, pk=pk, application__job__organization=request.user.organization,
    )
    if interview.status != 'COMPLETED':
        messages.error(request, 'Decisions can only be made on completed interviews.')
        return redirect('interviews:detail', pk=pk)

    decision = request.POST.get('decision', '').strip()
    notes = request.POST.get('recruiter_notes', '').strip()
    if decision not in dict(InterviewSession.DECISION_CHOICES):
        messages.error(request, 'Invalid decision.')
        return redirect('interviews:detail', pk=pk)

    interview.recruiter_decision = decision
    interview.recruiter_notes = notes
    interview.decision_made_at = timezone.now()
    interview.decision_made_by = request.user
    interview.save(update_fields=['recruiter_decision', 'recruiter_notes', 'decision_made_at', 'decision_made_by', 'updated_at'])

    # Mirror onto the Application status
    app = interview.application
    status_map = {
        'NEXT_ROUND': 'OFFERED',
        'REJECT': 'REJECTED',
        'RE_INTERVIEW': 'INTERVIEW_SCHEDULED',
        'HOLD': 'INTERVIEW_DONE',
    }
    new_app_status = status_map.get(decision)
    if new_app_status and app.status != new_app_status:
        app.status = new_app_status
        app.save(update_fields=['status'])

    messages.success(request, f"Decision recorded: {interview.get_recruiter_decision_display()}")
    return redirect('interviews:detail', pk=pk)


@login_required
def compare_interviews(request):
    """Side-by-side comparison of 2-3 completed interviews."""
    org = request.user.organization
    ids_raw = request.GET.get('ids', '')
    ids = [i.strip() for i in ids_raw.split(',') if i.strip()][:3]

    interviews = []
    if ids:
        interviews = list(InterviewSession.objects.filter(
            pk__in=ids,
            application__job__organization=org,
            status='COMPLETED',
        ).select_related('application__job'))

    # Available pool — completed interviews for this org
    available = InterviewSession.objects.filter(
        application__job__organization=org, status='COMPLETED',
    ).select_related('application__job').order_by('-overall_score')[:30]

    return render(request, 'interviews/compare.html', {
        'interviews': interviews,
        'available': available,
    })


@login_required
@require_POST
def cancel_interview(request, pk):
    interview = get_object_or_404(
        InterviewSession, pk=pk, application__job__organization=request.user.organization,
    )
    if interview.status in ('SCHEDULED',):
        interview.status = 'CANCELLED'
        interview.save(update_fields=['status'])
        messages.success(request, f"Interview with {interview.candidate_name} cancelled.")
    else:
        messages.error(request, 'Only scheduled interviews can be cancelled.')
    return redirect('interviews:list')


@login_required
@require_POST
def resend_invite(request, pk):
    interview = get_object_or_404(
        InterviewSession, pk=pk, application__job__organization=request.user.organization,
    )
    sent = send_interview_invite(interview, request)
    if sent:
        messages.success(request, f"Invite resent to {interview.candidate_email}.")
    else:
        messages.error(request, 'Could not send invite. Check email configuration.')
    return redirect('interviews:detail', pk=pk)


@login_required
@require_POST
def regenerate_questions(request, pk):
    """Recruiter action to re-generate AI interview questions."""
    interview = get_object_or_404(
        InterviewSession, pk=pk, application__job__organization=request.user.organization,
    )
    if interview.status not in ('SCHEDULED', 'IN_PROGRESS'):
        messages.error(request, 'Questions can only be regenerated for scheduled or in-progress interviews.')
        return redirect('interviews:detail', pk=pk)

    try:
        interview.questions = generate_questions_for_interview(interview)
        interview.save(update_fields=['questions'])
        messages.success(request, f'Successfully generated {len(interview.questions)} new questions.')
    except Exception as e:
        logger.error('Manual question regeneration failed for %s: %s', interview.pk, e)
        messages.error(request, f'Question generation failed: {e}. Check your Groq API key and try again.')

    return redirect('interviews:detail', pk=pk)


def _get_interview_or_400(token):
    try:
        return InterviewSession.objects.select_related('application__job__organization').get(
            interview_link_token=token,
        )
    except InterviewSession.DoesNotExist:
        return None


def interview_room(request, token):
    """The live interview room — candidate-facing, no auth, gated by joinable window."""
    interview = _get_interview_or_400(token)
    if interview is None:
        return render(request, 'interviews/room_blocked.html', {'reason': 'not_found'})

    if interview.status == 'COMPLETED':
        return render(request, 'interviews/room_blocked.html', {'reason': 'completed', 'interview': interview})
    if interview.status in ('CANCELLED', 'EXPIRED'):
        return render(request, 'interviews/room_blocked.html', {'reason': interview.status.lower(), 'interview': interview})
    if not interview.is_joinable:
        return render(request, 'interviews/room_blocked.html', {'reason': 'not_in_window', 'interview': interview})

    # Self-heal: if questions are empty, generate the seed question now
    if not interview.questions:
        try:
            interview.questions = generate_questions_for_interview(interview)
            interview.save(update_fields=['questions'])
            logger.info('Generated seed question for interview %s', interview.pk)
        except Exception as e:
            logger.error('Seed question generation failed for %s: %s', interview.pk, e)

    # Mark as in-progress on first entry
    if interview.status == 'SCHEDULED':
        interview.status = 'IN_PROGRESS'
        interview.meeting_started_at = timezone.now()
        interview.save(update_fields=['status', 'meeting_started_at'])

    # Pass only the first question (seed) — the rest are generated adaptively
    first_question = interview.questions[:1] if interview.questions else []

    return render(request, 'interviews/room.html', {
        'interview': interview,
        'questions': first_question,
    })


@csrf_exempt
@require_POST
def record_cheating_event(request, token):
    """Log a suspicious activity event during the interview."""
    interview = _get_interview_or_400(token)
    if interview is None or interview.status != 'IN_PROGRESS':
        return JsonResponse({'success': False, 'error': 'Interview not active'}, status=400)

    try:
        data = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return HttpResponseBadRequest('Invalid JSON')

    event_type = data.get('event_type')
    severity = data.get('severity', 'LOW')
    metadata = data.get('metadata', {})

    valid_events = dict(CheatingEvent.EVENT_CHOICES)
    valid_sevs = dict(CheatingEvent.SEVERITY_CHOICES)
    if event_type not in valid_events or severity not in valid_sevs:
        return JsonResponse({'success': False, 'error': 'Invalid event type or severity'}, status=400)

    CheatingEvent.objects.create(
        interview=interview,
        event_type=event_type,
        severity=severity,
        metadata=metadata if isinstance(metadata, dict) else {},
    )

    high_count = interview.cheating_events.filter(severity='HIGH').count()
    return JsonResponse({
        'success': True,
        'high_severity_count': high_count,
        'should_warn': high_count >= 1,
        'should_terminate': high_count >= 5,
    })


@csrf_exempt
@require_POST
def submit_answer(request, token):
    """Receive a transcribed answer (with optional audio for Whisper transcription) and evaluate via Groq."""
    interview = _get_interview_or_400(token)
    if interview is None or interview.status != 'IN_PROGRESS':
        return JsonResponse({'success': False, 'error': 'Interview not active'}, status=400)

    # Accept either JSON body or multipart with audio file
    if request.content_type and 'multipart' in request.content_type:
        try:
            question_id = int(request.POST.get('question_id') or 0)
        except (TypeError, ValueError):
            question_id = 0
        live_transcript = (request.POST.get('transcript') or '').strip()
        duration_seconds = int(request.POST.get('duration_seconds') or 0)
        audio_file = request.FILES.get('audio')
        # Transcribe with Whisper, fall back to live transcript
        transcript = transcribe_audio(audio_file, fallback_text=live_transcript) if audio_file else live_transcript
        data = {}
    else:
        try:
            data = json.loads(request.body or '{}')
        except json.JSONDecodeError:
            return HttpResponseBadRequest('Invalid JSON')
        question_id = data.get('question_id')
        transcript = (data.get('transcript') or '').strip()
        duration_seconds = int(data.get('duration_seconds') or 0)

    # Find the question in pre-generated list
    questions = interview.questions or []
    question = next((q for q in questions if q.get('id') == question_id), None)
    if question is None:
        return JsonResponse({'success': False, 'error': 'Question not found'}, status=400)

    # Evaluate (fail-soft)
    try:
        evaluation = evaluate_single_response(
            question_text=question.get('question', ''),
            evaluation_criteria=question.get('evaluation_criteria', ''),
            transcript=transcript,
            job_title=interview.job.title,
        )
    except Exception:
        evaluation = {
            'score': None, 'communication_score': None,
            'key_points_covered': [], 'missing_points': [],
            'feedback': 'Evaluation could not be completed.',
        }

    response_record = {
        'question_id': question_id,
        'question_text': question.get('question', ''),
        'question_type': question.get('type', ''),
        'transcript': transcript,
        'duration_seconds': duration_seconds,
        'submitted_at': timezone.now().isoformat(),
        **evaluation,
    }

    responses = interview.responses or []
    # Replace if same question already answered (allow re-record)
    responses = [r for r in responses if r.get('question_id') != question_id]
    responses.append(response_record)
    interview.responses = responses
    interview.save(update_fields=['responses', 'updated_at'])

    # ── Adaptive: generate the next question based on the full Q&A history ──
    next_question = None
    interview_done = False
    done_reason = ''
    try:
        result = generate_next_question(interview)
        if isinstance(result, dict) and result.get('done'):
            interview_done = True
            done_reason = result.get('reason', 'Interview complete.')
        else:
            # It's a new question — append to the interview's question list
            next_question = result
            questions = interview.questions or []
            questions.append(next_question)
            interview.questions = questions
            interview.save(update_fields=['questions'])
    except Exception as e:
        logger.error('Adaptive question generation failed for %s: %s', interview.pk, e)
        # If we have fewer than 5 questions answered, this is a problem.
        # If we have >= 5, gracefully end the interview.
        if len(interview.responses or []) >= 5:
            interview_done = True
            done_reason = 'Question generation unavailable. Sufficient data collected.'
        else:
            # Return error but don't end — the frontend can retry
            next_question = None

    return JsonResponse({
        'success': True,
        'evaluation': evaluation,
        'next_question': next_question,
        'interview_done': interview_done,
        'done_reason': done_reason,
    })


@csrf_exempt
@require_POST
def complete_interview(request, token):
    """Finalise: aggregate scores, deduct tokens, mark completed."""
    interview = _get_interview_or_400(token)
    if interview is None:
        return JsonResponse({'success': False, 'error': 'Interview not found'}, status=400)
    if interview.status == 'COMPLETED':
        return JsonResponse({'success': True, 'already_completed': True})

    interview.meeting_ended_at = timezone.now()

    # Aggregate
    summary = aggregate_interview_evaluation(interview)
    interview.evaluation = summary
    interview.overall_score = summary['overall_score']
    interview.integrity_score = summary['integrity_score']
    interview.overall_recommendation = summary['overall_recommendation']
    interview.status = 'COMPLETED'
    interview.save()

    # Update application status
    app = interview.application
    if app.status in ('INTERVIEW_SCHEDULED', 'SHORTLISTED'):
        app.status = 'INTERVIEW_DONE'
        app.save(update_fields=['status'])

    # Deduct tokens (fail-soft if insufficient)
    try:
        org = interview.job.organization
        cost = settings.TOKEN_COSTS.get('AI_INTERVIEW', 10)
        if org.has_tokens(cost):
            org.deduct_tokens(cost, 'AI_INTERVIEW', user=interview.created_by)
    except Exception:
        pass

    return JsonResponse({
        'success': True,
        'overall_score': summary['overall_score'],
        'recommendation': summary['overall_recommendation'],
    })


def candidate_landing(request, token):
    """Public landing page for candidates — no auth, validated by token."""
    interview = get_object_or_404(InterviewSession, interview_link_token=token)

    if interview.status in ('CANCELLED', 'EXPIRED'):
        return render(request, 'interviews/candidate_landing.html', {
            'interview': interview,
            'access_state': interview.status.lower(),
        })

    if interview.status == 'COMPLETED':
        return render(request, 'interviews/candidate_landing.html', {
            'interview': interview,
            'access_state': 'completed',
        })

    # Determine access state for UI
    if interview.is_joinable:
        state = 'joinable'
    elif interview.scheduled_at and interview.scheduled_at > timezone.now():
        state = 'upcoming'
    else:
        state = 'missed'

    return render(request, 'interviews/candidate_landing.html', {
        'interview': interview,
        'access_state': state,
    })

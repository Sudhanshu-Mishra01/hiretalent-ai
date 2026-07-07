from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from django.http import JsonResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.utils import timezone
from datetime import timedelta
import json

from apps.hiring.models import Application
from .models import AptitudeTest, AptitudeQuestion, AptitudeAssignment, AptitudeCheatingEvent
from .services import score_assignment, send_aptitude_invite


# ─── Permission helpers ────────────────────────────────────────

def _can_manage(user):
    return user.is_authenticated and (user.is_admin or getattr(user, 'can_manage_aptitude_tests', False))


def _get_assignment_or_400(token):
    try:
        return AptitudeAssignment.objects.select_related('test__organization').get(invite_token=token)
    except AptitudeAssignment.DoesNotExist:
        return None


# ─── Test management (recruiter side) ──────────────────────────

@login_required
def test_list(request):
    org = request.user.organization
    tests = AptitudeTest.objects.filter(organization=org).order_by('-updated_at')
    return render(request, 'aptitude/list.html', {
        'tests': tests,
        'can_manage': _can_manage(request.user),
    })


@login_required
def test_create(request):
    if not _can_manage(request.user):
        messages.error(request, 'You don\'t have permission to create aptitude tests. Ask your org admin.')
        return redirect('aptitude:list')

    if request.method == 'POST':
        test = AptitudeTest.objects.create(
            organization=request.user.organization,
            title=request.POST.get('title', 'Untitled Test').strip() or 'Untitled Test',
            description=request.POST.get('description', '').strip(),
            duration_minutes=int(request.POST.get('duration_minutes') or 30),
            passing_score=int(request.POST.get('passing_score') or 60),
            difficulty=request.POST.get('difficulty', 'MEDIUM'),
            shuffle_questions=bool(request.POST.get('shuffle_questions')),
            proctor_enabled=bool(request.POST.get('proctor_enabled', 'on')),
            show_results_immediately=bool(request.POST.get('show_results_immediately')),
            created_by=request.user,
        )
        return redirect('aptitude:edit', pk=test.pk)

    return render(request, 'aptitude/editor.html', {
        'test': None,
        'questions': [],
        'is_create': True,
    })


@login_required
def test_edit(request, pk):
    test = get_object_or_404(AptitudeTest, pk=pk, organization=request.user.organization)
    if not _can_manage(request.user):
        return HttpResponseForbidden('Permission denied')

    if request.method == 'POST':
        test.title = request.POST.get('title', test.title).strip() or test.title
        test.description = request.POST.get('description', '').strip()
        test.duration_minutes = int(request.POST.get('duration_minutes') or test.duration_minutes)
        test.passing_score = int(request.POST.get('passing_score') or test.passing_score)
        test.difficulty = request.POST.get('difficulty', test.difficulty)
        test.shuffle_questions = bool(request.POST.get('shuffle_questions'))
        test.proctor_enabled = bool(request.POST.get('proctor_enabled'))
        test.show_results_immediately = bool(request.POST.get('show_results_immediately'))
        test.save()
        messages.success(request, 'Test settings saved.')
        return redirect('aptitude:edit', pk=test.pk)

    return render(request, 'aptitude/editor.html', {
        'test': test,
        'questions': list(test.questions.all().values('id', 'order', 'question_text', 'question_type', 'options', 'correct_answer', 'points', 'explanation')),
        'is_create': False,
    })


@login_required
@require_POST
def save_questions(request, pk):
    """Receive the full questions array as JSON and replace existing questions atomically."""
    test = get_object_or_404(AptitudeTest, pk=pk, organization=request.user.organization)
    if not _can_manage(request.user):
        return JsonResponse({'success': False, 'error': 'Permission denied'}, status=403)
    try:
        data = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return HttpResponseBadRequest('Invalid JSON')

    questions = data.get('questions', [])
    if not isinstance(questions, list):
        return JsonResponse({'success': False, 'error': 'questions must be a list'}, status=400)

    # Replace strategy: delete old, recreate (test is rarely live during editing)
    test.questions.all().delete()
    for idx, q in enumerate(questions):
        AptitudeQuestion.objects.create(
            test=test,
            order=idx,
            question_text=(q.get('question_text') or '').strip(),
            question_type=q.get('question_type', 'SINGLE_CHOICE'),
            options=q.get('options') or [],
            correct_answer=(q.get('correct_answer') or '').strip(),
            points=int(q.get('points') or 1),
            explanation=(q.get('explanation') or '').strip(),
        )
    return JsonResponse({'success': True, 'count': len(questions)})


@login_required
def test_detail(request, pk):
    test = get_object_or_404(AptitudeTest, pk=pk, organization=request.user.organization)
    assignments = test.assignments.all().order_by('-created_at')
    completed = assignments.filter(status='COMPLETED')

    avg_score = 0
    pass_rate = 0
    if completed.exists():
        from django.db.models import Avg, Count, Q
        avg_score = completed.aggregate(Avg('score'))['score__avg'] or 0
        passed = completed.filter(passed=True).count()
        pass_rate = (passed / completed.count()) * 100 if completed.count() else 0

    return render(request, 'aptitude/test_detail.html', {
        'test': test,
        'assignments': assignments,
        'stats': {
            'total': assignments.count(),
            'completed': completed.count(),
            'avg_score': round(avg_score, 1),
            'pass_rate': round(pass_rate, 1),
        },
        'can_manage': _can_manage(request.user),
    })


@login_required
@require_POST
def test_delete(request, pk):
    test = get_object_or_404(AptitudeTest, pk=pk, organization=request.user.organization)
    if not _can_manage(request.user):
        return HttpResponseForbidden('Permission denied')
    title = test.title
    test.delete()
    messages.success(request, f'Deleted "{title}".')
    return redirect('aptitude:list')


@login_required
def test_send(request, pk):
    """Send an aptitude test to one or more candidates."""
    test = get_object_or_404(AptitudeTest, pk=pk, organization=request.user.organization)
    if not test.questions.exists():
        messages.error(request, 'Add at least one question before sending this test.')
        return redirect('aptitude:edit', pk=test.pk)

    if request.method == 'POST':
        deadline_str = request.POST.get('deadline', '').strip()
        candidates_raw = request.POST.get('candidates', '').strip()

        try:
            deadline = timezone.datetime.fromisoformat(deadline_str)
            if timezone.is_naive(deadline):
                deadline = timezone.make_aware(deadline)
        except (ValueError, TypeError):
            messages.error(request, 'Invalid deadline.')
            return redirect('aptitude:send', pk=test.pk)

        if deadline <= timezone.now() + timedelta(minutes=test.duration_minutes):
            messages.error(request, 'Deadline must be at least the test duration in the future.')
            return redirect('aptitude:send', pk=test.pk)

        # Parse candidates: lines of "Name <email>" or just "email"
        sent = 0
        for line in candidates_raw.splitlines():
            line = line.strip()
            if not line: continue
            name, email = '', line
            if '<' in line and '>' in line:
                name = line.split('<')[0].strip()
                email = line.split('<')[1].split('>')[0].strip()
            elif ',' in line:
                parts = [p.strip() for p in line.split(',')]
                if '@' in parts[0]:
                    email, name = parts[0], (parts[1] if len(parts) > 1 else '')
                else:
                    name, email = parts[0], (parts[1] if len(parts) > 1 else '')
            if '@' not in email: continue

            assignment = AptitudeAssignment.objects.create(
                test=test,
                candidate_name=name or email.split('@')[0],
                candidate_email=email,
                deadline=deadline,
                status='PENDING',
                created_by=request.user,
            )
            send_aptitude_invite(assignment, request)
            sent += 1

        if sent:
            messages.success(request, f'Sent {sent} invite{"s" if sent > 1 else ""}.')
        else:
            messages.warning(request, 'No valid email addresses found.')
        return redirect('aptitude:test_detail', pk=test.pk)

    # Pre-fill from a job's shortlisted candidates if job_pk passed
    job_pk = request.GET.get('job_pk')
    preset_candidates = ''
    if job_pk:
        try:
            apps = Application.objects.filter(job__pk=int(job_pk), job__organization=request.user.organization, status__in=['SHORTLISTED', 'INTERVIEW_DONE'])
            preset_candidates = '\n'.join(f'{a.candidate_name} <{a.candidate_email}>' for a in apps)
        except (ValueError, TypeError):
            pass

    default_deadline = (timezone.now() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M')
    return render(request, 'aptitude/send.html', {
        'test': test,
        'default_deadline': default_deadline,
        'preset_candidates': preset_candidates,
    })


@login_required
def assignment_list(request):
    org = request.user.organization
    qs = AptitudeAssignment.objects.filter(test__organization=org).select_related('test').order_by('-created_at')
    status_filter = request.GET.get('status', '')
    if status_filter:
        qs = qs.filter(status=status_filter)
    return render(request, 'aptitude/assignment_list.html', {
        'assignments': qs,
        'status_filter': status_filter,
    })


@login_required
def assignment_detail(request, pk):
    assignment = get_object_or_404(AptitudeAssignment.objects.select_related('test'),
                                   pk=pk, test__organization=request.user.organization)
    return render(request, 'aptitude/assignment_detail.html', {
        'assignment': assignment,
    })


@login_required
@require_POST
def assignment_resend(request, pk):
    assignment = get_object_or_404(AptitudeAssignment, pk=pk, test__organization=request.user.organization)
    send_aptitude_invite(assignment, request)
    messages.success(request, f'Invite resent to {assignment.candidate_email}.')
    return redirect('aptitude:assignment_detail', pk=pk)


@login_required
@require_POST
def assignment_cancel(request, pk):
    assignment = get_object_or_404(AptitudeAssignment, pk=pk, test__organization=request.user.organization)
    if assignment.status in ('PENDING', 'IN_PROGRESS'):
        assignment.status = 'CANCELLED'
        assignment.save(update_fields=['status'])
        messages.success(request, 'Assignment cancelled.')
    return redirect('aptitude:assignment_detail', pk=pk)


# ─── Candidate-side (public) ───────────────────────────────────

def candidate_landing(request, token):
    assignment = _get_assignment_or_400(token)
    if assignment is None:
        return render(request, 'aptitude/blocked.html', {'reason': 'not_found'})

    # Expire if past deadline
    if assignment.status in ('PENDING', 'IN_PROGRESS') and assignment.deadline < timezone.now():
        assignment.status = 'EXPIRED'
        assignment.save(update_fields=['status'])

    return render(request, 'aptitude/candidate_landing.html', {'assignment': assignment})


def test_room(request, token):
    assignment = _get_assignment_or_400(token)
    if assignment is None:
        return render(request, 'aptitude/blocked.html', {'reason': 'not_found'})
    if assignment.status == 'COMPLETED':
        return render(request, 'aptitude/blocked.html', {'reason': 'completed', 'assignment': assignment})
    if assignment.status in ('CANCELLED', 'EXPIRED'):
        return render(request, 'aptitude/blocked.html', {'reason': assignment.status.lower(), 'assignment': assignment})
    if assignment.deadline < timezone.now():
        assignment.status = 'EXPIRED'
        assignment.save(update_fields=['status'])
        return render(request, 'aptitude/blocked.html', {'reason': 'expired', 'assignment': assignment})

    # Mark as started on first entry
    if assignment.status == 'PENDING':
        assignment.status = 'IN_PROGRESS'
        assignment.started_at = timezone.now()
        assignment.save(update_fields=['status', 'started_at'])

    questions = list(assignment.test.questions.values('id', 'order', 'question_text', 'question_type', 'options', 'points'))
    if assignment.test.shuffle_questions:
        import random
        random.shuffle(questions)

    # Strip is_correct flags before sending to candidate
    for q in questions:
        if q.get('options'):
            q['options'] = [{'id': o['id'], 'text': o['text']} for o in q['options']]

    return render(request, 'aptitude/room.html', {
        'assignment': assignment,
        'test': assignment.test,
        'questions': questions,
    })


@csrf_exempt
@require_POST
def api_save_answer(request, token):
    assignment = _get_assignment_or_400(token)
    if assignment is None or assignment.status != 'IN_PROGRESS':
        return JsonResponse({'success': False, 'error': 'Test not active'}, status=400)
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return HttpResponseBadRequest('Invalid JSON')

    qid = data.get('question_id')
    answer = data.get('answer')
    responses = assignment.responses or []
    # Replace by question_id
    responses = [r for r in responses if r.get('question_id') != qid]
    responses.append({'question_id': qid, 'answer': answer, 'saved_at': timezone.now().isoformat()})
    assignment.responses = responses
    assignment.save(update_fields=['responses'])
    return JsonResponse({'success': True})


@csrf_exempt
@require_POST
def api_record_event(request, token):
    assignment = _get_assignment_or_400(token)
    if assignment is None or assignment.status != 'IN_PROGRESS':
        return JsonResponse({'success': False, 'error': 'Test not active'}, status=400)
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return HttpResponseBadRequest('Invalid JSON')

    event_type = data.get('event_type')
    severity = data.get('severity', 'LOW')
    metadata = data.get('metadata', {})

    if event_type not in dict(AptitudeCheatingEvent.EVENT_CHOICES):
        return JsonResponse({'success': False, 'error': 'Invalid event'}, status=400)

    AptitudeCheatingEvent.objects.create(
        assignment=assignment, event_type=event_type, severity=severity,
        metadata=metadata if isinstance(metadata, dict) else {},
    )

    high_count = assignment.cheating_events.filter(severity='HIGH').count()
    return JsonResponse({
        'success': True,
        'high_severity_count': high_count,
        'should_warn': high_count >= 1,
        'should_terminate': high_count >= 5,
    })


@csrf_exempt
@require_POST
def api_submit_test(request, token):
    assignment = _get_assignment_or_400(token)
    if assignment is None:
        return JsonResponse({'success': False, 'error': 'Not found'}, status=404)
    if assignment.status == 'COMPLETED':
        return JsonResponse({'success': True, 'already_completed': True, 'score': assignment.score})

    score_assignment(assignment)

    return JsonResponse({
        'success': True,
        'score': assignment.score,
        'passed': assignment.passed,
        'show_results': assignment.test.show_results_immediately,
    })

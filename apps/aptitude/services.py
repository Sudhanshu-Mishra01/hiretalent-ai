"""Aptitude-specific helpers: scoring, email invites."""
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone


def score_assignment(assignment):
    """Compute score, integrity, pass status from the responses + cheating events. Saves the assignment."""
    test = assignment.test
    questions = list(test.questions.all())
    responses_map = {r['question_id']: r for r in (assignment.responses or [])}

    correct_count = 0
    points_earned = 0
    points_total = sum(q.points for q in questions)

    enriched_responses = []
    for q in questions:
        r = responses_map.get(q.id, {})
        given = r.get('answer')
        is_correct = q.is_correct(given) if given is not None and given != '' else False
        if is_correct:
            correct_count += 1
            points_earned += q.points
        enriched_responses.append({
            'question_id': q.id,
            'question_text': q.question_text,
            'question_type': q.question_type,
            'answer': given,
            'is_correct': is_correct,
            'points_earned': q.points if is_correct else 0,
            'points_total': q.points,
        })

    total_count = len(questions)
    raw_pct = (points_earned / points_total * 100) if points_total else 0

    # Integrity penalty
    severity_penalty = {'LOW': 2, 'MED': 6, 'HIGH': 15}
    penalty = sum(severity_penalty.get(e.severity, 0) for e in assignment.cheating_events.all())
    integrity = max(0, 100 - penalty)

    # Final score blends raw_pct with integrity (80/20 weight) — small integrity drag, never below 0
    final = max(0, raw_pct * 0.8 + integrity * 0.2)

    assignment.responses = enriched_responses
    assignment.score = round(final, 1)
    assignment.correct_count = correct_count
    assignment.total_count = total_count
    assignment.points_earned = points_earned
    assignment.points_total = points_total
    assignment.integrity_score = integrity
    assignment.passed = raw_pct >= test.passing_score
    assignment.completed_at = timezone.now()
    assignment.status = 'COMPLETED'
    assignment.save()
    return assignment


def build_invite_url(request, assignment):
    path = reverse('aptitude:candidate_landing', kwargs={'token': assignment.invite_token})
    return request.build_absolute_uri(path)


def send_aptitude_invite(assignment, request):
    """Email the candidate their aptitude test invite."""
    invite_url = build_invite_url(request, assignment)
    org = assignment.test.organization
    context = {
        'assignment': assignment,
        'test': assignment.test,
        'candidate_name': assignment.candidate_name,
        'org_name': org.name,
        'deadline': assignment.deadline,
        'duration_minutes': assignment.test.duration_minutes,
        'invite_url': invite_url,
    }

    subject = f"Aptitude Test: {assignment.test.title} — {org.name}"
    text_body = render_to_string('aptitude/invite_email.txt', context)
    html_body = render_to_string('aptitude/invite_email.html', context)
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@hiretalent.app')

    msg = EmailMultiAlternatives(
        subject=subject, body=text_body, from_email=from_email, to=[assignment.candidate_email],
    )
    msg.attach_alternative(html_body, 'text/html')
    return msg.send(fail_silently=True)

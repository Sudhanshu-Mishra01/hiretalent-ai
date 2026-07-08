"""Interview-specific helpers: question generation, evaluation, email invites, calendar attachments."""
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta, timezone as dt_tz
import uuid

from apps.hiring.ai_services import get_groq_client, _parse_json


def transcribe_audio(audio_file, fallback_text=''):
    """Transcribe audio via Groq Whisper. Returns transcript string, falls back to fallback_text on failure."""
    if not audio_file:
        return fallback_text
    try:
        client = get_groq_client()
        # Groq expects a file-like object with .name attribute
        if hasattr(audio_file, 'read'):
            audio_file.seek(0)
            result = client.audio.transcriptions.create(
                file=(getattr(audio_file, 'name', 'answer.webm'), audio_file.read(), 'audio/webm'),
                model='whisper-large-v3',
                language='en',
                response_format='text',
                temperature=0.0,
            )
            # Groq returns a string when response_format='text'
            return str(result).strip() if result else fallback_text
    except Exception as e:
        # Log? For now, fail-soft to live transcript
        return fallback_text
    return fallback_text


def evaluate_single_response(question_text, evaluation_criteria, transcript, job_title):
    """Score a single candidate answer. Returns a dict with score, key points, feedback."""
    if not transcript or len(transcript.strip()) < 5:
        return {
            'score': 0,
            'communication_score': 0,
            'key_points_covered': [],
            'missing_points': ['No audible answer'],
            'feedback': 'Candidate did not provide a substantive answer.',
        }

    system_msg = (
        "You are an objective interview evaluator. "
        "Output ONLY a single valid JSON object — no prose, no markdown fences."
    )
    prompt = f"""Score this interview response objectively.

JOB: {job_title}
QUESTION: {question_text}
EVALUATION CRITERIA: {evaluation_criteria}

CANDIDATE'S TRANSCRIBED ANSWER:
{transcript[:2500]}

Return JSON:
{{
  "score": <0-10, how well the answer matches the criteria>,
  "communication_score": <0-10, clarity, structure, confidence>,
  "key_points_covered": ["bullet point covered 1", ...],
  "missing_points": ["bullet point missed 1", ...],
  "feedback": "1-2 sentence specific feedback — what was strong, what was missing"
}}

Be fair but rigorous. A vague answer is 3-4, a solid answer is 6-7, an excellent specific answer is 8-10."""

    client = get_groq_client()
    response = client.chat.completions.create(
        model=settings.GROQ_MODEL,
        messages=[
            {"role": "system", "content": system_msg},
            {"role": "user", "content": prompt},
        ],
        temperature=0.3,
        max_tokens=600,
    )
    return _parse_json(response.choices[0].message.content)


def aggregate_interview_evaluation(interview):
    """Compute overall score, integrity score, and recommendation from per-question responses."""
    responses = interview.responses or []

    # Per-answer aggregate
    if responses:
        scores = [r.get('score', 0) for r in responses if r.get('score') is not None]
        comm_scores = [r.get('communication_score', 0) for r in responses if r.get('communication_score') is not None]
        avg_content = (sum(scores) / len(scores)) * 10 if scores else 0  # 0-100
        avg_comm = (sum(comm_scores) / len(comm_scores)) * 10 if comm_scores else 0
    else:
        avg_content = 0
        avg_comm = 0

    # Integrity = 100 - cheating penalty
    severity_penalty = {'LOW': 2, 'MED': 6, 'HIGH': 15}
    cheating_events = interview.cheating_events.all()
    penalty = sum(severity_penalty.get(e.severity, 0) for e in cheating_events)
    integrity_score = max(0, 100 - penalty)

    # Overall = content (60%) + communication (20%) + integrity (20%)
    overall = (avg_content * 0.6) + (avg_comm * 0.2) + (integrity_score * 0.2)

    # Recommendation
    if overall >= 80 and integrity_score >= 85:
        recommendation = 'STRONG_YES'
    elif overall >= 70 and integrity_score >= 75:
        recommendation = 'YES'
    elif overall >= 55:
        recommendation = 'MAYBE'
    elif overall >= 40:
        recommendation = 'NO'
    else:
        recommendation = 'STRONG_NO'

    # Strengths / gaps roll-up
    all_covered = []
    all_missed = []
    for r in responses:
        all_covered.extend(r.get('key_points_covered', []))
        all_missed.extend(r.get('missing_points', []))

    return {
        'overall_score': round(overall, 1),
        'content_score': round(avg_content, 1),
        'communication_score': round(avg_comm, 1),
        'integrity_score': integrity_score,
        'overall_recommendation': recommendation,
        'cheating_events_count': cheating_events.count(),
        'cheating_penalty': penalty,
        'strengths': all_covered[:8],
        'gaps': all_missed[:8],
    }


# ── Shared interview context builder ──────────────────────────
def _interview_context(interview):
    """Return common context strings re-used by both seed and adaptive generators."""
    job = interview.job
    app = interview.application
    resume_excerpt = (app.resume_text or '')[:2500] if hasattr(app, 'resume_text') else ''
    skills = job.skills_required or []
    difficulty = interview.difficulty
    difficulty_brief = {
        'EASY': 'foundational and supportive — focus on understanding basics and motivation',
        'MEDIUM': 'real-world and applied — focus on practical scenarios the candidate has likely faced',
        'HARD': 'deep and challenging — focus on edge cases, system design, and trade-offs',
    }.get(difficulty, 'real-world and applied')
    return {
        'job_title': job.title,
        'department': job.department or 'Not specified',
        'skills': ', '.join(skills) if skills else 'Not specified',
        'jd_snippet': (job.description or '')[:600],
        'candidate_name': app.candidate_name,
        'resume_excerpt': resume_excerpt or '(no resume on file — generate generic questions for this role)',
        'recruiter_notes': interview.interview_notes or '(none)',
        'difficulty': difficulty,
        'difficulty_brief': difficulty_brief,
        'duration_minutes': interview.duration_minutes,
    }


def generate_questions_for_interview(interview):
    """Generate a single seed (opening) question to kick off the adaptive interview."""
    ctx = _interview_context(interview)

    system_msg = (
        "You generate interview questions for hiring. "
        "Output ONLY a single valid JSON array with exactly ONE question — "
        "no prose, no markdown fences, no commentary."
    )

    prompt = f"""Generate ONE strong opening question for this interview.

ROLE: {ctx['job_title']}
DEPARTMENT: {ctx['department']}
REQUIRED SKILLS: {ctx['skills']}
JD SNIPPET: {ctx['jd_snippet']}

CANDIDATE: {ctx['candidate_name']}
RESUME EXCERPT:
{ctx['resume_excerpt']}

INTERVIEW NOTES FROM RECRUITER: {ctx['recruiter_notes']}

DIFFICULTY: {ctx['difficulty']} — {ctx['difficulty_brief']}

The opening question should be a BEHAVIORAL or PROJECT question that:
- Puts the candidate at ease while still being substantive
- References something specific from their resume if possible
- Sets the tone for a {ctx['difficulty'].lower()}-difficulty interview

Return a JSON array of exactly 1 object:
[
  {{
    "id": 1,
    "question": "the full question text",
    "type": "BEHAVIORAL" | "PROJECT",
    "expected_duration_seconds": 90,
    "evaluation_criteria": "what a strong answer looks like — concrete, 2-3 lines",
    "based_on": "what informed this question"
  }}
]

Return ONLY valid JSON."""

    client = get_groq_client()
    response = client.chat.completions.create(
        model=settings.GROQ_MODEL,
        messages=[
            {"role": "system", "content": system_msg},
            {"role": "user", "content": prompt},
        ],
        temperature=0.6,
        max_tokens=600,
    )
    return _parse_json(response.choices[0].message.content)


def generate_next_question(interview):
    """Adaptively generate the next interview question based on the full Q&A history.

    Returns:
        dict — either a question object (``{"id": N, "question": ..., ...}``)
               or a done signal (``{"done": true, "reason": "..."}``).
    """
    ctx = _interview_context(interview)
    questions = interview.questions or []
    responses = interview.responses or []
    num_asked = len(questions)

    # Build Q&A transcript for the AI
    qa_lines = []
    for q in questions:
        resp = next((r for r in responses if r.get('question_id') == q.get('id')), None)
        answer_text = resp.get('transcript', '(no answer)') if resp else '(not yet answered)'
        score = resp.get('score', '?') if resp else '?'
        comm = resp.get('communication_score', '?') if resp else '?'
        feedback = resp.get('feedback', '') if resp else ''
        qa_lines.append(
            f"Q{q['id']} [{q.get('type','?')}]: {q['question']}\n"
            f"   Answer: {answer_text[:400]}\n"
            f"   Score: {score}/10 | Communication: {comm}/10\n"
            f"   Feedback: {feedback}"
        )
    qa_history = '\n\n'.join(qa_lines) if qa_lines else '(no questions asked yet)'

    # Calculate time context
    elapsed_minutes = 0
    if interview.meeting_started_at:
        from django.utils import timezone as tz
        elapsed_minutes = int((tz.now() - interview.meeting_started_at).total_seconds() / 60)
    remaining_minutes = max(0, ctx['duration_minutes'] - elapsed_minutes)

    system_msg = (
        "You are an expert AI interviewer conducting a live adaptive interview. "
        "You decide what to ask next based on the candidate's previous answers. "
        "Output ONLY a single valid JSON object — no prose, no markdown fences."
    )

    prompt = f"""You are conducting an adaptive interview. Analyse the conversation so far and decide the NEXT action.

═══ INTERVIEW CONTEXT ═══
ROLE: {ctx['job_title']}
DEPARTMENT: {ctx['department']}
REQUIRED SKILLS: {ctx['skills']}
JD SNIPPET: {ctx['jd_snippet']}
DIFFICULTY: {ctx['difficulty']} — {ctx['difficulty_brief']}
RECRUITER NOTES: {ctx['recruiter_notes']}

CANDIDATE: {ctx['candidate_name']}
RESUME EXCERPT:
{ctx['resume_excerpt']}

═══ INTERVIEW SO FAR ({num_asked} questions asked, {elapsed_minutes} min elapsed, {remaining_minutes} min remaining) ═══
{qa_history}

═══ YOUR TASK ═══
Decide: should you ask another question, or end the interview?

RULES FOR CONTINUING:
- Minimum 5 questions before you can end (you've asked {num_asked} so far)
- Maximum 12 questions total
- If remaining time < 3 minutes, you MUST end
- If a previous answer scored ≤ 4/10: ask a FOLLOW-UP probing that same area deeper
- If a previous answer scored 5–7/10: ask about an ADJACENT or related skill
- If all recent answers scored ≥ 8/10: explore a NEW uncovered skill area
- Prioritize required skills that haven't been assessed yet
- Balance question types: BEHAVIORAL, TECHNICAL, PROJECT, SITUATIONAL
- Don't repeat topics that have already been covered well (score ≥ 7)
- Reference specific resume content for PROJECT questions

RULES FOR ENDING:
- You've asked ≥ 5 questions AND all required skills have been reasonably assessed
- OR you've asked 12 questions (hard cap)
- OR remaining time < 3 minutes

IF CONTINUING, return:
{{
  "done": false,
  "id": {num_asked + 1},
  "question": "the full question text",
  "type": "BEHAVIORAL" | "TECHNICAL" | "PROJECT" | "SITUATIONAL",
  "expected_duration_seconds": 90,
  "evaluation_criteria": "what a strong answer looks like — concrete, 2-3 lines",
  "based_on": "what informed this question (e.g. 'weak answer on X' or 'uncovered skill: Y')",
  "reasoning": "brief 1-line explanation of why you chose this question next"
}}

IF ENDING, return:
{{
  "done": true,
  "reason": "brief explanation of why the interview has enough data",
  "skills_covered": ["skill1", "skill2", ...],
  "skills_gap": ["skill that wasn't fully assessed", ...]
}}

Return ONLY valid JSON."""

    client = get_groq_client()
    response = client.chat.completions.create(
        model=settings.GROQ_MODEL,
        messages=[
            {"role": "system", "content": system_msg},
            {"role": "user", "content": prompt},
        ],
        temperature=0.5,
        max_tokens=800,
    )
    return _parse_json(response.choices[0].message.content)


def build_invite_url(request, interview):
    path = reverse('interviews:candidate_landing', kwargs={'token': interview.interview_link_token})
    return request.build_absolute_uri(path)


def build_ics_attachment(interview, invite_url):
    """Build a minimal .ics calendar file as a string."""
    fmt = '%Y%m%dT%H%M%SZ'
    start_utc = interview.scheduled_at.astimezone(dt_tz.utc)
    end_utc = start_utc + timedelta(minutes=interview.duration_minutes)
    now_utc = timezone.now().astimezone(dt_tz.utc)
    uid = str(uuid.uuid4()) + '@hiretalent'

    job_title = interview.job.title.replace(',', '\\,')
    summary = f"AI Interview — {job_title}"
    description = (
        f"Your AI interview with {interview.application.job.organization.name}.\\n\\n"
        f"Join here: {invite_url}\\n\\nDuration: {interview.duration_minutes} minutes"
    )

    return (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "PRODID:-//Hiretalent//Interview//EN\r\n"
        "CALSCALE:GREGORIAN\r\n"
        "METHOD:REQUEST\r\n"
        "BEGIN:VEVENT\r\n"
        f"UID:{uid}\r\n"
        f"DTSTAMP:{now_utc.strftime(fmt)}\r\n"
        f"DTSTART:{start_utc.strftime(fmt)}\r\n"
        f"DTEND:{end_utc.strftime(fmt)}\r\n"
        f"SUMMARY:{summary}\r\n"
        f"DESCRIPTION:{description}\r\n"
        f"URL:{invite_url}\r\n"
        "STATUS:CONFIRMED\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )


def send_interview_invite(interview, request):
    """Send the candidate an invite email with .ics attachment and a join link."""
    invite_url = build_invite_url(request, interview)
    org = interview.job.organization

    context = {
        'interview': interview,
        'candidate_name': interview.candidate_name,
        'job_title': interview.job.title,
        'org_name': org.name,
        'scheduled_at': interview.scheduled_at,
        'duration_minutes': interview.duration_minutes,
        'invite_url': invite_url,
    }

    subject = f"Your AI Interview for {interview.job.title} at {org.name}"
    text_body = render_to_string('interviews/invite_email.txt', context)
    html_body = render_to_string('interviews/invite_email.html', context)
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@hiretalent.app')

    msg = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=from_email,
        to=[interview.candidate_email],
    )
    msg.attach_alternative(html_body, 'text/html')
    msg.attach('interview.ics', build_ics_attachment(interview, invite_url), 'text/calendar')
    return msg.send(fail_silently=True)

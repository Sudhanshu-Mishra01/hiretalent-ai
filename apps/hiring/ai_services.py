from groq import Groq
from django.conf import settings
import json


def get_groq_client():
    return Groq(api_key=settings.GROQ_API_KEY)


def _parse_json(raw: str) -> dict | list:
    """Extract and parse JSON from LLM output, fixing literal control chars inside strings."""
    # Determine which delimiter appears first — try that one first
    obj_start = raw.find('{')
    arr_start = raw.find('[')
    pairs = [('{', '}'), ('[', ']')]
    if arr_start != -1 and (obj_start == -1 or arr_start < obj_start):
        pairs = [('[', ']'), ('{', '}')]

    for open_ch, close_ch in pairs:
        start = raw.find(open_ch)
        if start == -1:
            continue
        end = raw.rfind(close_ch) + 1
        if end <= start:
            continue
        chunk = raw[start:end]
        # First try as-is
        try:
            return json.loads(chunk)
        except json.JSONDecodeError:
            pass
        # Sanitise: escape literal control characters inside JSON strings
        cleaned = []
        in_string = False
        escape_next = False
        _escapes = {'\n': '\\n', '\r': '\\r', '\t': '\\t'}
        for ch in chunk:
            if escape_next:
                cleaned.append(ch)
                escape_next = False
            elif ch == '\\':
                cleaned.append(ch)
                escape_next = True
            elif ch == '"':
                in_string = not in_string
                cleaned.append(ch)
            elif in_string and ch in _escapes:
                cleaned.append(_escapes[ch])
            else:
                cleaned.append(ch)
        return json.loads(''.join(cleaned))
    raise ValueError("No JSON object found in LLM response")


def generate_jd(title, department, experience, skills, work_type, additional_context=""):
    client = get_groq_client()
    system_msg = (
        "You are a senior talent acquisition specialist. "
        "You output ONLY a single valid JSON object — no prose before or after it, "
        "no markdown fences, no meta-commentary, no notes about word counts or constraints."
    )
    prompt = f"""Write a compelling job description for the role below. Target: a strong candidate who is currently employed and needs a genuine reason to switch.

Role: {title}
Department: {department}
Experience Required: {experience}
Key Skills: {', '.join(skills) if skills else 'Not specified'}
Work Type: {work_type}
Additional Context: {additional_context}

Return this exact JSON shape:

{{
  "description": "3 paragraphs separated by a blank line. Each paragraph is 3 sentences. Para 1: what problem this person will own and why it matters — specific, not generic. Para 2: what the day-to-day looks like — name actual tools ({', '.join(skills[:3]) if skills else 'relevant technologies'}) and the types of challenges they will tackle. Para 3: the mindset that wins here — ownership style, pace, how decisions get made. No sentences starting with 'We are looking for', 'Join our team', 'In this role you will'. Write as if briefing a smart friend, not publishing a corporate ad.",

  "responsibilities": ["10 items. Each is one specific, outcome-oriented sentence. Name real tools and measurable results. No vague verbs like 'assist with' or 'support'."],

  "requirements": ["8 items. Each states a concrete must-have: specific years, named frameworks, or measurable proof points. No soft-skill padding."],

  "nice_to_have": ["6 items. Emerging or complementary tech that genuinely differentiates candidates for this specific stack."]
}}

Tailor every point to the skills listed. If skills include LangChain → mention LangGraph agents, tool-calling, memory modules. If Gen AI → RAG, embeddings, vector DBs, prompt engineering, fine-tuning. If Python → async, type hints, pytest."""

    response = client.chat.completions.create(
        model=settings.GROQ_MODEL,
        messages=[
            {"role": "system", "content": system_msg},
            {"role": "user", "content": prompt},
        ],
        temperature=0.7,
        max_tokens=3000,
    )
    content = response.choices[0].message.content
    return _parse_json(content)


def screen_resume(resume_text, job_description, job_requirements, job_skills):
    client = get_groq_client()
    prompt = f"""You are an expert technical recruiter. Analyze this resume against the job requirements.

=== JOB DESCRIPTION ===
{job_description[:1000]}

=== REQUIREMENTS ===
{job_requirements[:500]}

=== REQUIRED SKILLS ===
{', '.join(job_skills) if job_skills else 'Not specified'}

=== CANDIDATE RESUME ===
{resume_text[:3000]}

Return a JSON object with these exact keys:
{{
  "overall_score": <number 0-100>,
  "skill_match_score": <number 0-100>,
  "experience_score": <number 0-100>,
  "experience_years": <integer — total years of relevant experience extracted from resume, e.g. 4>,
  "matched_skills": ["use exact names from REQUIRED SKILLS list — semantic match, not keyword only. If job needs 'Backend' and resume shows Django/FastAPI/REST APIs, count it matched"],
  "missing_skills": ["skills from REQUIRED SKILLS that are genuinely absent — not just worded differently"],
  "bonus_skills": ["3-5 notable skills the candidate has BEYOND the required list that add real value for this role"],
  "relevant_projects": [
    {{"title": "short project or role title", "impact": "one sentence on why this is directly relevant to this specific role"}}
  ],
  "strengths": ["strength1", "strength2", "strength3"],
  "gaps": ["gap1", "gap2"],
  "recommendation": "STRONG_YES|YES|MAYBE|NO",
  "summary": "2-3 sentence summary of the candidate fit"
}}

IMPORTANT — matched_skills: Use semantic reasoning. 'Backend' matches if the resume demonstrates Django, FastAPI, REST APIs, Flask, Node.js or similar backend work — do NOT just search for the literal word. Be fair and accurate, not just a keyword scanner.
IMPORTANT — bonus_skills: Only list skills genuinely demonstrated in the resume that are not in the required list. Make them specific (e.g. "Power BI dashboards" not just "BI").
IMPORTANT — relevant_projects: Extract 2-3 actual projects or roles from the resume that are most relevant to this job. Use real names/titles from the resume.

Be objective and data-driven. Return ONLY valid JSON."""

    response = client.chat.completions.create(
        model=settings.GROQ_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
        max_tokens=1024,
    )
    content = response.choices[0].message.content
    return _parse_json(content)


def generate_interview_questions(job_title, job_description, skills, num_questions=6):
    client = get_groq_client()
    prompt = f"""You are a senior interviewer. Generate interview questions for this role.

Role: {job_title}
Key Skills: {', '.join(skills) if skills else 'General'}
Job Context: {job_description[:500]}

Generate {num_questions} interview questions. Mix of:
- 2 behavioral questions (STAR format)
- 2 technical/skills questions  
- 1 situational question
- 1 motivation/culture fit question

Return a JSON array:
[
  {{
    "id": 1,
    "question": "Question text here",
    "type": "BEHAVIORAL|TECHNICAL|SITUATIONAL|MOTIVATION",
    "expected_duration_seconds": 90,
    "evaluation_criteria": "What to look for in the answer"
  }}
]

Return ONLY valid JSON array."""

    response = client.chat.completions.create(
        model=settings.GROQ_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.6,
        max_tokens=2048,
    )
    content = response.choices[0].message.content
    return _parse_json(content)


def parse_resume_contact(resume_text):
    """Fast contact-info extraction from resume text. Mostly regex + AI fallback for name.

    Returns: {"name": str, "email": str, "phone": str, "headline": str, "ai_filled": [field, ...]}
    """
    import re
    text = (resume_text or '').strip()
    if not text:
        return {"name": "", "email": "", "phone": "", "headline": "", "ai_filled": []}

    # Regex: cheap + deterministic
    email_match = re.search(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', text)
    email = email_match.group(0) if email_match else ''

    # Phone — accept Indian/international formats
    phone_match = re.search(r'(\+?\d[\d\s\-().]{8,}\d)', text)
    phone = ''
    if phone_match:
        raw = phone_match.group(0)
        digits = re.sub(r'[^\d+]', '', raw)
        if 9 <= len(digits.lstrip('+')) <= 15:
            phone = digits

    # AI for name + a one-line professional headline
    client = get_groq_client()
    prompt = f"""Extract the candidate's full name and a one-line professional headline from this resume text.

Resume (first 1500 chars):
{text[:1500]}

Return STRICTLY this JSON, nothing else:
{{
  "name": "Full Name as written on the resume — leave empty string if not confidently found",
  "headline": "A 6-12 word professional headline summarising the candidate, e.g. 'Senior Backend Engineer, 5y Python/Django' — leave empty if uncertain"
}}"""

    try:
        response = client.chat.completions.create(
            model=settings.GROQ_MODEL,
            messages=[
                {"role": "system", "content": "Output one valid JSON object only. No markdown, no commentary."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
            max_tokens=200,
        )
        parsed = _parse_json(response.choices[0].message.content) or {}
        name = (parsed.get('name') or '').strip()
        headline = (parsed.get('headline') or '').strip()
    except Exception:
        name, headline = '', ''

    ai_filled = []
    if name:
        ai_filled.append('name')
    if headline:
        ai_filled.append('headline')
    return {
        "name": name,
        "email": email,
        "phone": phone,
        "headline": headline,
        "ai_filled": ai_filled,
    }


def suggest_skills(title, department='', experience=''):
    """Return 10-12 relevant skills for a job title. Used in JD creation UX."""
    client = get_groq_client()
    prompt = f"""Suggest 10-12 most relevant, current, in-demand technical and soft skills required to succeed in this role.

Role: {title}
Department: {department or '—'}
Experience Level: {experience or '—'}

Rules:
- Use exact, hire-ready names (e.g. "Django REST Framework", not "REST API stuff").
- Mix: 70% hard/technical skills + 30% domain or soft skills truly relevant to the role.
- No generic filler like "team player" or "good communication" unless the role is leadership-focused.
- Order them by how essential they are.

Return STRICTLY this JSON object:
{{
  "skills": ["Skill 1", "Skill 2", ...]
}}"""

    response = client.chat.completions.create(
        model=settings.GROQ_MODEL,
        messages=[
            {"role": "system", "content": "Output one valid JSON object only."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.4,
        max_tokens=400,
    )
    parsed = _parse_json(response.choices[0].message.content) or {}
    skills = parsed.get('skills') or []
    # Defensive cleanup
    return [s.strip() for s in skills if isinstance(s, str) and s.strip()][:12]


def extract_linkedin_profile(profile_text, linkedin_url=''):
    client = get_groq_client()
    prompt = f"""You are an expert HR data extractor. Extract structured candidate information from this LinkedIn profile text.

LinkedIn URL: {linkedin_url or 'Not provided'}

Profile Text:
{profile_text[:4000]}

Return a JSON object with these exact keys:
{{
  "name": "Full name",
  "title": "Current job title",
  "company": "Current company",
  "location": "City, Country",
  "email": "email if visible, else empty string",
  "phone": "phone if visible, else empty string",
  "experience_years": <estimated total years as integer>,
  "skills": ["skill1", "skill2", "skill3", "skill4", "skill5"],
  "summary": "3-4 sentence professional summary based on the profile",
  "education": "Highest degree and institution",
  "previous_companies": ["company1", "company2"],
  "languages": ["language1"],
  "linkedin_score": <0-100 profile completeness and strength score>
}}

Extract all information accurately. If something is not available, use an empty string or empty list. Return ONLY valid JSON."""

    response = client.chat.completions.create(
        model=settings.GROQ_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
        max_tokens=1024,
    )
    content = response.choices[0].message.content
    return _parse_json(content)


def evaluate_interview_response(question, expected_criteria, transcript, job_title):
    client = get_groq_client()
    prompt = f"""You are evaluating a candidate's interview response.

Job: {job_title}
Question: {question}
Evaluation Criteria: {expected_criteria}

Candidate's Answer:
{transcript}

Return a JSON object:
{{
  "score": <number 0-10>,
  "key_points_covered": ["point1", "point2"],
  "missing_points": ["gap1"],
  "communication_score": <number 0-10>,
  "feedback": "2 sentence constructive feedback"
}}

Return ONLY valid JSON."""

    response = client.chat.completions.create(
        model=settings.GROQ_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
        max_tokens=512,
    )
    content = response.choices[0].message.content
    return _parse_json(content)

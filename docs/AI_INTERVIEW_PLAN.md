# AI Interview Feature — Implementation Plan

A three-stage build-out for the AI-powered video interview module. Stage 1 is foundational scheduling, Stage 2 is the live interview room with cheating detection, Stage 3 is reporting and analytics.

---

## Tech Stack Decisions

| Concern | Choice | Reason |
|---|---|---|
| Video/screen capture | Browser-native `getUserMedia` + `getDisplayMedia` | No third-party fees, stays in-app |
| Speech-to-text | Web Speech API | Free, browser-native, decent accuracy |
| Text-to-speech | Browser `SpeechSynthesis` | For AI question playback |
| Face / cheating ML | `face-api.js` (TinyFaceDetector + 68-point landmarks) | Runs in-browser, no GPU server |
| Realtime events | Django Channels + Redis WebSocket | Cheating alerts streamed to recruiter |
| AI Q&A + evaluation | Groq (existing integration) | Already wired via `ai_services.py` |
| Token cost | 10 tokens per completed interview | Already in `TOKEN_COSTS.AI_INTERVIEW` |
| Browser support | Chrome / Edge full; Firefox partial; Safari blocked | face-api.js + screen-share constraints |

---

## STAGE 1 — Foundation: Scheduling, Models & Candidate Invitation

**Goal:** Recruiter schedules an interview, candidate gets a working invite link with system check.

### Models
| Model | Key fields |
|---|---|
| `InterviewSession` (extended) | `application` (FK), `scheduled_at`, `duration_minutes`, `difficulty` (EASY/MEDIUM/HARD), `status` (SCHEDULED/IN_PROGRESS/COMPLETED/CANCELLED/NO_SHOW/EXPIRED), `interview_link_token`, `meeting_started_at`, `meeting_ended_at`, `final_score`, `overall_recommendation`, `interview_notes`, `questions` (JSONField — pre-generated) |
| `CheatingEvent` (Stage 2) | `interview`, `timestamp`, `event_type`, `severity`, `screenshot_url`, `metadata` |

### URLs
- `interviews/` — recruiter list
- `interviews/schedule/<job_pk>/` — schedule new interview(s)
- `interviews/<uuid:pk>/` — recruiter detail
- `interviews/invite/<token>/` — public candidate landing (no auth)
- `interviews/<uuid:pk>/cancel/` — recruiter cancels

### Flow
1. Recruiter opens job → "Schedule Interview" → modal with shortlisted candidates, datetime picker, difficulty
2. On submit: create `InterviewSession` per candidate, generate questions via `generate_interview_questions()`, save to `questions` JSON field
3. Email candidate with unique invite link + `.ics` calendar attachment
4. Candidate clicks link → public landing page (system check: camera/mic/screen-share/browser/network)
5. "Join Interview" button enabled only within ±15 min of scheduled time (Stage 2 wires the actual room)

### Stage 1 Deliverables
- [x] Models extended + migration
- [x] Recruiter scheduling UI (filter shortlisted candidates, datetime, difficulty, duration)
- [x] Email invite with calendar attachment
- [x] Candidate public landing + system check
- [x] Pre-generated questions saved to DB
- [x] Sidebar "Interviews" becomes a live link (SOON badge removed)

---

## STAGE 2 — Live Interview Room: Capture, Monitoring & AI Conversation

**Goal:** Candidate enters the room, AI asks questions, monitors for cheating in real-time, scores each answer.

### Interview Room UI (`templates/interviews/room.html`)
- Split layout: candidate webcam (top-right thumbnail), AI avatar / question text (center), screen-share preview (bottom-right thumbnail)
- TTS reads question aloud + on-screen text
- Web Speech API records candidate response + live transcription
- Next question auto-advances on silence detection (10s pause) or candidate clicks "Next"
- Timer per question + overall

### Cheating Detection (client-side JS, all checks fire WebSocket events)
| Check | Trigger | Severity |
|---|---|---|
| Tab/window switch | `document.visibilityState === 'hidden'` | HIGH |
| No face detected | face-api.js returns 0 faces for >2s | MED |
| Multiple faces | face-api.js returns >1 face | HIGH |
| Suspicious gaze | head pose yaw/pitch threshold exceeded for >3s | LOW |
| Screen share stopped | `MediaStream.getTracks().onended` | HIGH |
| Cursor on extra display | mouse leaves viewport bounds (multi-monitor) | MED |
| Sudden screen change | screen-share frame diff spike (paste detected) | LOW |

Each event: logged to `CheatingEvent`, captures 256×256 webcam + screen thumbnails (~30KB jpegs), shows toast to candidate, 3 HIGH severity events → auto-flag for manual review.

### Realtime Pipeline
- `Django Channels` consumer at `/ws/interview/<token>/`
- Recruiter dashboard can join the same room as observer (read-only) to see live cheating alerts

### AI Evaluation
- After each answer, `evaluate_interview_response()` scores transcript against `evaluation_criteria`
- Saves score + feedback to `responses` JSON
- Optional: follow-up question generated if score is weak (configurable threshold)

### Stage 2 Deliverables
- [ ] Interview room UI with all media streams
- [ ] face-api.js integration for face monitoring
- [ ] Visibility / cursor / screen monitoring
- [ ] Django Channels + Redis setup
- [ ] Per-answer AI evaluation pipeline
- [ ] Auto-finalise interview on completion + deduct 10 tokens

---

## STAGE 3 — Reports, Analytics & Recruiter Decisions

**Goal:** Recruiter gets a deep, actionable evaluation; cheating is reviewable; decisions are easy.

### Interview Report Page (`templates/interviews/report.html`)
- **KPI cards** — Overall, Communication, Technical, Integrity (100 − cheating penalty)
- **Cheating timeline** — chart with timestamps, severity, hover thumbnails
- **Q-by-Q breakdown** — question + transcript + AI score + feedback + key points covered/missed
- **Strengths & gaps** synthesized panel
- **Recommendation** — STRONG_YES / YES / MAYBE / NO with reasoning
- **Replay** — chronological scrubber with candidate audio + transcript

### Recruiter Decisions
- "Move to next round" / "Reject" / "Request additional interview" buttons
- `Application` status auto-updates on decision
- Hiring manager notes section

### Comparison Mode
- Side-by-side comparison of 2–3 candidates for the same role
- Heatmap of scores across question types

### Analytics Dashboard
- Avg duration, score distribution, top cheating types, completion rate, drop-off points

### Stage 3 Deliverables
- [x] Detailed report view (KPI cards, transcripts + per-question AI scores, strengths/gaps)
- [x] Cheating timeline visualisation (color-coded markers positioned by timestamp)
- [x] Recruiter decision flow + Application status sync (4 outcomes, auto-mirror to Application)
- [x] Side-by-side comparison view (picker + 2-3 card layout)
- [x] Analytics widgets (5 KPI tiles on interviews list)
- [x] **Bonus: STT accuracy fix** — per-question MediaRecorder + Groq Whisper server-side transcription with live captions as fallback; editable transcript before submit

### Decisions taken during build
- **Observer mode skipped** — recruiter sees the result summary only, not mid-interview live view (per user preference)
- **Django Channels skipped** — all monitoring is client-side, events posted via plain HTTP, no Redis dependency required

---

## Cross-Cutting Concerns
- **Consent** — Candidate must accept ToS + recording disclosure before entering room
- **Recording storage** — Audio only by default (GDPR-friendly, cheap); video kept 30 days then auto-purged
- **Token deduction** — 10 tokens deducted on completion (not at scheduling — no-shows are free)
- **Failure modes** — If candidate's mic/webcam drops mid-interview, auto-pause + notify recruiter
- **Browser block** — Safari shown a "use Chrome/Edge" page; mobile devices warned of limited support

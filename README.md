# HireTalent 🚀
### The AI-Powered Recruitment, Assessment & Proctoring Platform

HireTalent is a next-generation, multi-tenant Applicant Tracking System (ATS) and talent screening platform. It automates key phases of recruitment—from job description generation and resume parsing to Google-Forms-style aptitude testing and real-time proctored AI video interviews.

---

## 🌟 Key Features

### 1. Multi-Tenant Architecture & RBAC
- Complete multi-tenant isolation for organizations.
- Role-Based Access Control (RBAC) with pre-configured roles: **Super Admin**, **Org Admin**, **HR Manager**, and **Viewer**.
- Fine-grained team permission settings for assessment management.

### 2. Sourcing & Screening
- **AI Job Description Generator**: Quickly generate structured, optimized job descriptions using LLMs (powered by Groq Llama 3.3).
- **Resume Upload & Parsing**: Bulk upload resumes with automated parsing and skill-matching scores.
- **LinkedIn Lead Extraction**: Sourcing tool to extract and capture candidate leads directly from social profiles.
- **Bulk Email Campaigns**: Outreach tool for candidate recruitment drives.

### 3. Google-Forms-Style Aptitude Tests
- **Interactive Test Editor**: Support for multiple question types (single choice, multiple choice, short answer, numeric).
- **Time-Boxed Sessions**: Set strict deadlines and limits per exam.
- **Web-Proctoring Suite**: Automatically deters cheating with:
  - Copy-paste blocking
  - Dev-Tools detection
  - Tab/visibility tracking
  - AI auto-grading and integrity reporting.

### 4. AI-Proctored Video Interview Rooms
- **System Checks**: Verification checklist for camera, microphone, screen-share, and connection quality.
- **Interactive Interview Room**: Split-layout UI displaying candidate webcam, screen share, and AI question prompts.
- **Text-to-Speech (TTS)** reads interview questions, and **Groq Whisper** handles server-side Speech-to-Text transcription.
- **AI Proctoring Engine**: Monitor for integrity signals in real-time:
  - Multiple faces / no face detection (client-side `face-api.js`)
  - Gaze tracking (head pose pitch and yaw detection)
  - Browser tab switches
  - Cursor boundaries monitoring
- **Recruiter Report & Decision Engine**:
  - Detailed KPI scoring cards (Technical, Communication, Integrity, etc.).
  - Side-by-side comparison matrix for multiple candidates.
  - One-click application status sync.

### 5. Stripe-Ready Subscriptions & Token Billing
- Built-in token economy configuration (`settings.TOKEN_COSTS`) covering JD generation, resume screening, and AI interviews.
- Tiered subscription management (Starter, Pro, Business, Enterprise) with Stripe checkout integration.
- Custom token pack top-ups and auto-overflow billing configurations.

---

## 🛠️ Technology Stack

- **Backend Framework**: Django 6+ (Python 3.11+)
- **Frontend Architecture**: HTML5, Vanilla CSS (Glassmorphic styles), Alpine.js, and HTMX for dynamic, zero-page-refresh interactions.
- **In-Browser ML**: `face-api.js` (TinyFaceDetector) for lightweight client-side face proctoring.
- **AI Engines**: Groq API (Llama 3.3 70B for evaluations, Whisper for Speech-to-Text).
- **Static Assets & CDN**: Whitenoise compression, Cloudflare proxying, and AWS S3/DigitalOcean Spaces configurations.
- **Database**: PostgreSQL (Production) / SQLite (Development).
- **Background Tasks**: Celery & Redis (caching and task queues).

---

## 📂 Project Structure

```text
├── apps/
│   ├── accounts/       # User management, Organizations, and Profiles
│   ├── aptitude/       # Custom test builders, assignments, and proctoring logs
│   ├── dashboard/      # HR & Candidate central workspace, system stats, announcement system
│   ├── hiring/         # Jobs directory, resume parsers, email campaigns, and LinkedIn leads
│   ├── interviews/     # AI Video interview setup, room UI, Whisper STT, and scoring report
│   ├── screening/      # Resume comparison & candidate matching
│   └── subscriptions/  # Plan templates, Token ledgers, and Stripe webhook handler
├── config/             # Project settings, URL configurations, WSGI/ASGI entrypoints
├── docs/               # In-depth architectural designs and guides
├── static/             # Global CSS styles, JS utilities, and libraries
├── templates/          # Base structures, emails, and global custom layouts
├── manage.py           # Django administrative entrypoint
└── cred.txt            # Pre-seeded test credentials
```

---

## 🚀 Getting Started

### 📋 Prerequisites
- Python 3.11+
- Redis (running locally or remotely)
- A Groq API Key (for core AI functionality)

### ⚙️ Quick Installation

1. **Clone the Repository:**
   ```bash
   git clone https://github.com/<your-username>/hiretalent.git
   cd hiretalent
   ```

2. **Configure Environment Variables:**
   Create a `.env` file in the root directory:
   ```bash
   SECRET_KEY=your-django-secret-key
   DEBUG=True
   ALLOWED_HOSTS=localhost,127.0.0.1
   DATABASE_URL=sqlite:///db.sqlite3
   GROQ_API_KEY=gsk_your_groq_key_here
   REDIS_URL=redis://localhost:6379/0
   ```

3. **Install Dependencies:**
   Create and activate your virtual environment, then install requirements:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```
   *(Note: Ensure requirements.txt is populated. If not, install `django environ django-htmx django-tailwind djangorestframework django-storages whitenoise groq celery redis`)*

4. **Run Database Migrations:**
   ```bash
   python manage.py migrate
   ```

5. **Seed Demo Data & Admin Account:**
   The codebase includes a command to seed sample organizations (TechNova, GrowthLabs) and test candidates:
   ```bash
   python manage.py seed_demo
   ```
   To create a superuser for the admin panel:
   ```bash
   python manage.py createsuperuser
   ```

6. **Start the Server:**
   ```bash
   python manage.py runserver 9001
   ```
   Open your browser and navigate to `http://127.0.0.1:9001/` to access the application. Refer to `cred.txt` for pre-seeded user logins.

---

## 📝 License

This project is proprietary. All rights are reserved. You may view the source code for educational and review purposes, but you may not use, copy, modify, distribute, or host the software without explicit written permission from the copyright owner. See the [LICENSE](file:///Volumes/D%20drive/Personal%20Projects/HR_Management/LICENSE) file for details.

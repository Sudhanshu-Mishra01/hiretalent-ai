# Hiretalent — Setup, Costing & Operations Guide

Complete reference for deploying, operating, and pricing the Hiretalent platform. Read this before deciding on hosting, pricing tiers, or scaling plans.

---

## 1. Server Requirements

### Development (single dev machine)
| Component | Spec | Notes |
|---|---|---|
| OS | macOS / Linux / WSL2 | Windows native works but venv is finicky |
| Python | 3.11+ | We use 3.13 |
| RAM | 4 GB | 8 GB comfortable |
| Disk | 5 GB | SQLite is fine for dev |

### Production — Bootstrap (1–50 orgs)
| Component | Spec | Why |
|---|---|---|
| CPU | 2 vCPU | Django sync workers + background tasks |
| RAM | 4 GB | App + DB on one box |
| Disk | 40 GB SSD | Media files, DB, logs |
| OS | Ubuntu 22.04 LTS | Best-supported with our stack |
| PostgreSQL | 14+ | Required for JSONField + indexes |
| Redis | 7+ | Caching, future Celery queue |
| Nginx | latest | Reverse proxy + static files |
| Gunicorn | 21+ | WSGI server, 2–4 workers |
| Domain + SSL | Let's Encrypt (free) | Cloudflare for CDN |

**Recommended VPS:** DigitalOcean / Hetzner / Linode — **4 GB Premium droplet (~$24/mo)**.

### Production — Growth (50–500 orgs)
- 8 GB RAM, 4 vCPU
- Separate managed PostgreSQL (DigitalOcean Managed DB — $15/mo for 1GB)
- Redis as a separate service or stay co-located
- Object storage (S3 / DO Spaces) for resumes, recordings, avatars
- CDN (Cloudflare Pro $20/mo) for static assets

### Production — Scale (500+ orgs)
- Load-balanced app servers (2+ instances behind a load balancer)
- Managed PostgreSQL with read replicas
- Redis cluster (Upstash / DO managed)
- Dedicated worker nodes for AI-heavy tasks
- Multi-region or CDN edge caching

---

## 2. Third-Party Services

### Paid services we currently use or recommend

| Service | Purpose | Pricing | Required? |
|---|---|---|---|
| **Groq API** | LLM inference (Llama 3.3 70B, Whisper) | $0.59 / 1M input tokens, $0.79 / 1M output tokens, $0.111 / hour Whisper | **Yes** — core AI features |
| **Stripe** | Payments, subscriptions | 2.9% + $0.30 per successful card charge (US); 1.4% + $0.25 (EU SEPA) | **Yes** — billing |
| **SendGrid** | Transactional email | Free 100/day; Essentials $19.95/mo for 50k | **Yes** — invites, notifications |
| **DigitalOcean Spaces** / AWS S3 | Object storage (resumes, screenshots) | DO Spaces $5/mo for 250GB; S3 $0.023/GB | **Yes** — media |
| **Cloudflare Pro** | CDN, DDoS, image optimisation | $20/mo | Recommended |
| **Sentry** | Error tracking | Free 5k events/mo; Team $26/mo | Recommended |
| **Twilio / MSG91** | SMS, WhatsApp notifications | $0.0075/SMS US; MSG91 ₹0.18/SMS India | Optional (add-on feature) |
| **Algolia / Meilisearch Cloud** | Full-text search | Free tier; Pro from $50/mo | Optional (Phase 2) |
| **VPS (DigitalOcean / Hetzner)** | Server | $12–80/mo depending on size | **Yes** |
| **Domain** | DNS | ~$12/year (Namecheap, Porkbun) | **Yes** |

### Free / open-source we depend on

| Tool | Purpose |
|---|---|
| Django 6 | Web framework |
| PostgreSQL | Primary database |
| Redis | Cache (future: Celery broker) |
| Alpine.js | Reactive UI |
| HTMX | Partial page updates |
| Lucide icons | Icon set |
| face-api.js | In-browser face detection (no server cost) |
| marked.js | Markdown rendering |
| Web Speech API | Live STT in browser |
| Browser SpeechSynthesis | TTS for questions |
| WebRTC (getUserMedia / getDisplayMedia) | Camera + screen capture |
| Let's Encrypt | Free SSL certs |
| Gunicorn + Nginx | Hosting stack |

---

## 3. Monthly Cost Estimation (Platform Owner — *you*)

### Tier A — Bootstrap (1–25 orgs, ~100 active users)

| Item | Cost |
|---|---|
| VPS (4 GB DO droplet) | $24 |
| Domain + Cloudflare Free | $1.25 |
| Object storage (S3, ~20 GB) | $5 |
| SendGrid Free | $0 |
| Groq API (~10M tokens/mo) | $7–15 |
| Sentry Free | $0 |
| **Total** | **~$40/month** |

### Tier B — Growth (25–250 orgs, ~1,500 users)

| Item | Cost |
|---|---|
| App VPS (8 GB) | $60 |
| Managed PostgreSQL (4 GB) | $40 |
| Cloudflare Pro | $20 |
| Object storage (~100 GB) | $20 |
| SendGrid Essentials (50k emails) | $20 |
| Groq API (~150M tokens/mo) | $120 |
| Sentry Team | $26 |
| Stripe fees | pass-through |
| **Total** | **~$300/month** |

### Tier C — Scale (250–1,500 orgs, ~10k users)

| Item | Cost |
|---|---|
| 2× App VPS (8 GB) + LB | $180 |
| Managed PostgreSQL (8 GB + replica) | $120 |
| Redis managed | $30 |
| Cloudflare Pro + R2 storage | $40 |
| SendGrid Pro (250k emails) | $90 |
| Groq API (~1.5B tokens/mo) | $1,000 |
| Sentry Business | $80 |
| Misc (monitoring, backup) | $60 |
| **Total** | **~$1,600/month** |

### Per-org gross-margin guide

At Tier B you serve ~250 orgs for $300/mo infra → **$1.20 per org per month in raw cost**. The AI usage is the biggest variable cost — token-billing the customer protects margin.

---

## 4. Suggested Pricing for End Users (Your Customers)

### Subscription Tiers

| | **Starter** | **Professional** ⭐ | **Business** | **Enterprise** |
|---|---|---|---|---|
| Price | **$29 / mo** | **$99 / mo** | **$299 / mo** | Custom |
| Seats | 1 admin + 2 HR | 5 total | Unlimited | Unlimited |
| Tokens/month | 200 | 1,000 | 5,000 | Custom |
| Job postings | Unlimited | Unlimited | Unlimited | Unlimited |
| AI JD Generation | ✓ | ✓ | ✓ | ✓ |
| AI Resume Screening | ✓ | ✓ | ✓ | ✓ |
| AI Interviews | — | ✓ (10/mo) | ✓ (50/mo) | ✓ |
| Aptitude Tests | — | ✓ | ✓ | ✓ |
| LinkedIn Lead Extraction | — | — | ✓ | ✓ |
| Bulk Email Campaigns | — | — | ✓ | ✓ |
| Job Board Auto-Posting | — | — | ✓ | ✓ |
| Advanced Analytics | — | — | ✓ | ✓ |
| API Access | — | — | — | ✓ |
| SSO / SAML | — | — | — | ✓ |
| Priority Support | — | Email | Chat + Email | Dedicated CSM |
| Audit Logs | — | — | 90 days | Unlimited |
| Data residency | — | — | — | ✓ |

**Annual discount: 20% off** (10 months for 12).
**Trial: 14 days, 100 tokens, no card required.**

### Token Packs (top-ups beyond plan allowance)

| Pack | Tokens | Price | Per-token |
|---|---|---|---|
| Small | 100 | $10 | $0.100 |
| Medium | 500 | $40 | $0.080 |
| Large | 2,000 | $140 | $0.070 |
| Bulk | 10,000 | $600 | $0.060 |

### Token costs per action (already defined in `settings.TOKEN_COSTS`)

| Action | Tokens | Customer-facing $ (at $0.10/token) |
|---|---|---|
| JD Generation | 5 | $0.50 |
| Resume Screening | 2 | $0.20 |
| AI Interview (full) | 10 | $1.00 |
| LinkedIn Lead extract | 1 | $0.10 |
| Aptitude Test grade | 0 (free — questions are pre-set) | $0 |
| Bulk email send | 1 per 50 emails | $0.10 |

### Add-on à la carte pricing (monthly, on top of any plan)

| Add-on | Price | Use case |
|---|---|---|
| LinkedIn Lead Extraction | $39 | Recruiters sourcing passive candidates |
| Bulk Email Campaigns | $29 | High-volume outreach |
| Job Board Auto-Posting | $59 | Multi-platform syndication |
| Advanced Analytics | $49 | Detailed funnel + AI insights |
| WhatsApp Notifications | $19 | Faster candidate engagement |

---

## 5. Recommendations for Combining Features into Plans

1. **Combine "Starter" into a lead-magnet** — keep the price low ($29) and use it for self-serve sign-ups; most will upgrade once they need interviews.
2. **Make AI Interview + Aptitude Tests the "Pro" hook** — these are the highest-value, hardest-to-build features. Bundling them at Pro creates clear upgrade pressure.
3. **Bundle all add-ons at Business** — recovering $176/mo of à-la-carte pricing for $299 feels generous and discourages cherry-picking.
4. **Annual billing with 20% off** — improves cash flow and reduces churn ~30% in industry data.
5. **Free trial WITHOUT card** — friction-free trial increases activation 3x. 100 trial tokens cost you ~$0.10 in Groq; cheap acquisition.
6. **Referral credit** — give existing orgs 100 tokens for each new paid signup they refer. Drives organic growth at a tiny cost.
7. **Usage-based overflow** — when an org exceeds their monthly tokens, auto-charge for the next token pack rather than blocking. Higher revenue per account.
8. **Industry verticals** — once you have 50+ Pro/Business customers, offer "Hiretalent for Healthcare", "for Tech", "for Sales" with vertical-tuned AI prompts. Justifies a 20–30% price premium.

---

## 6. Environment Variables (Required)

Set these via `.env` file or system env. The Super Admin → Platform Config screen lets you override most at runtime via DB.

```bash
# Django
SECRET_KEY=<random-50-chars>
DEBUG=False
ALLOWED_HOSTS=app.hiretalent.com,www.hiretalent.com
DATABASE_URL=postgres://user:pass@host:5432/hiretalent

# Groq (required)
GROQ_API_KEY=gsk_...
GROQ_MODEL=llama-3.3-70b-versatile

# Stripe (required for billing)
STRIPE_SECRET_KEY=sk_live_...
STRIPE_PUBLIC_KEY=pk_live_...
STRIPE_WEBHOOK_SECRET=whsec_...

# Email (required)
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.sendgrid.net
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=apikey
EMAIL_HOST_PASSWORD=SG.xxxxx
DEFAULT_FROM_EMAIL=noreply@hiretalent.com

# Storage (optional — defaults to local)
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
AWS_STORAGE_BUCKET_NAME=hiretalent-media
AWS_S3_REGION_NAME=ap-south-1

# Sentry (optional)
SENTRY_DSN=https://...@sentry.io/...

# Redis (optional, future)
REDIS_URL=redis://localhost:6379/0
```

---

## 7. Deployment Checklist

- [ ] Domain registered + DNS pointed to VPS
- [ ] Ubuntu 22.04 VPS provisioned
- [ ] PostgreSQL 14 installed + DB created
- [ ] Redis installed
- [ ] Python 3.11+ venv set up
- [ ] `requirements.txt` installed
- [ ] `.env` populated (see above)
- [ ] `python manage.py migrate`
- [ ] `python manage.py collectstatic`
- [ ] `python manage.py createsuperuser`
- [ ] Gunicorn systemd service running
- [ ] Nginx reverse proxy configured
- [ ] Let's Encrypt SSL via certbot
- [ ] Stripe webhook endpoint registered (`/stripe/webhook/`)
- [ ] Stripe pricing tiers seeded (via Super Admin → Pricing)
- [ ] First org created + given trial tokens
- [ ] Backup cron job for PostgreSQL dumps (daily → S3)
- [ ] Sentry DSN added
- [ ] Cloudflare proxy enabled

---

## 8. Operational Notes

- **Backups**: PostgreSQL `pg_dump` daily, uploaded to S3 with 30-day retention.
- **Monitoring**: Sentry for errors, UptimeRobot (free) for ping checks every 5 min.
- **Token alerts**: Set up email alert when org token balance < 50 (already in code).
- **Stripe webhooks**: Critical — without them you won't know when payments succeed. Use Stripe CLI in dev.
- **AI costs**: Watch Groq dashboard weekly. If usage spikes, audit which orgs are screening huge batches.
- **Data retention**: Interview recordings 30 days, then auto-purge. Cheating screenshots 60 days.
- **Compliance**: GDPR — provide a "delete my data" endpoint for candidates. SOC2 — out of scope until Enterprise customers demand it.

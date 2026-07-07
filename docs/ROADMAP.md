# Hiretalent — Product Roadmap

Living document. Done items are checked. Next-up items are the priority queue.

---

## ✅ Phase 1 — Core (shipped)

- [x] Multi-tenant orgs + RBAC (Admin / HR / Viewer)
- [x] Job posting + AI JD generation
- [x] Resume upload + parsing
- [x] AI resume screening with skill matching + bonus skills
- [x] LinkedIn lead extraction (addon)
- [x] Bulk email campaigns (addon)
- [x] Job board posting preview (addon)
- [x] Token-based billing
- [x] Leads hub (placeholder for future sources)

## ✅ Phase 2 — AI Interview (shipped)

- [x] Interview scheduling with question pre-generation
- [x] Live interview room (camera + screen share)
- [x] Real-time face / tab / screen monitoring
- [x] Per-question AI evaluation
- [x] Groq Whisper for accurate transcription
- [x] Comprehensive report + recruiter decision flow
- [x] Side-by-side comparison view
- [x] Decision auto-syncs to Application status

## ✅ Phase 3 — Aptitude Tests (shipped)

- [x] Google-Forms-style test editor
- [x] 4 question types (single/multi-choice, text, number)
- [x] Time-boxed assignments with deadlines
- [x] AI proctoring (face, tab, copy, paste, dev-tools)
- [x] Auto-grading + integrity score
- [x] Per-HR test-management permission via Team page

---

## 🎯 Phase 4 — NEXT TARGET: Add-ons Marketplace v2

The current add-on system is binary (on/off, admin-flag flip). The next phase makes it a real marketplace with self-serve activation via Stripe.

### Stage 4.1 — Foundation
- [ ] Stripe integration (Checkout + Customer Portal + Webhooks)
- [ ] `PricingPlan` model — Starter / Pro / Business / Enterprise
- [ ] `OrgSubscription` model — links org to active plan
- [ ] `Payment` model — one-off transactions (token packs, addons)
- [ ] Subscription state machine (trial → active → past_due → canceled)
- [ ] Super Admin → Platform Config screen with key management

### Stage 4.2 — Self-serve activation
- [ ] Public pricing page (marketing)
- [ ] In-app upgrade modal — Stripe Checkout redirect
- [ ] Add-on storefront page — buy individual add-ons monthly
- [ ] Token pack store — top-up flow
- [ ] Auto-overflow billing (when monthly tokens exhausted, charge next pack)
- [ ] Stripe Customer Portal embed for self-service billing management

### Stage 4.3 — Recurring & growth
- [ ] Annual plans with 20% discount
- [ ] Trial period (14 days, no card required, 100 tokens)
- [ ] Referral system (100 tokens per new paid signup referred)
- [ ] Coupon codes
- [ ] Invoicing + downloadable PDFs
- [ ] Tax calculation (Stripe Tax)

### Stage 4.4 — Super Admin Power Tools
- [ ] Comprehensive overview (MRR, churn, growth chart)
- [ ] Subscription management (force-upgrade, refund, comp tokens)
- [ ] Stripe transaction explorer
- [ ] Pricing plan editor (live in DB, no redeploy)
- [ ] Promo / discount management
- [ ] Org suspension with grace period
- [ ] Audit log (every admin action)
- [ ] System health (Groq usage, error rates, response times)
- [ ] Email broadcast to all admins
- [ ] Internal staff RBAC (Support / Finance / Engineering roles)

---

## 🔮 Phase 5 — Future ideas (not committed)

### Sourcing
- [ ] Job board API integration (LinkedIn, Naukri, Indeed actual posting via paid APIs)
- [ ] Referral portal for orgs (employees submit referrals via link)
- [ ] Career site builder (white-label public job board)

### Candidate experience
- [ ] Candidate accounts — track applications across orgs
- [ ] Resume builder powered by JD
- [ ] Async video questions (no real-time)

### Workflow
- [ ] ATS-style kanban board (drag candidates between stages)
- [ ] Email sequences (drip campaigns to silent candidates)
- [ ] Calendar integration (Google / Outlook for interview scheduling)
- [ ] Slack / Teams notifications

### AI deepening
- [ ] Resume parsing improvements (structured contact info, links)
- [ ] AI-generated rejection emails (kind, specific, actionable)
- [ ] AI sourcing — given a JD, search the web for matching profiles
- [ ] Multilingual support (Hindi, Spanish, French interview UI)

### Enterprise
- [ ] SSO (SAML / OIDC)
- [ ] SCIM for user provisioning
- [ ] Custom branding (white-label)
- [ ] Audit log export
- [ ] Data residency (EU / IN / US regions)
- [ ] On-prem / VPC deployment

---

## Pricing strategy notes (linked to SETUP_GUIDE.md)

- Starter is intentionally cheap → land-and-expand
- Pro is the hero plan → AI Interview + Aptitude make it sticky
- Business bundles all add-ons → kills à-la-carte cherry-picking
- Enterprise sells on compliance + SLA, not features

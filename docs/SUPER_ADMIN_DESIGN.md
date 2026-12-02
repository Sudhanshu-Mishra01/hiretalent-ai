# Super Admin Panel — Design Spec

Complete UX & feature specification for the platform owner's control center.

---

## Information Architecture (sidebar)

```
COMMAND CENTER          (default landing page — the morning briefing)
   └── Overview          MRR · alerts · today's activity · quick actions

CUSTOMERS               (everything about your orgs and users)
   ├── Organizations     Search + filter + bulk actions
   ├── Org Detail        "Customer 360" — one page, all actions
   └── Users             Cross-org user search + impersonate

REVENUE                 (money in / money owed)
   ├── Subscriptions     Active subs, churn, MRR breakdown
   ├── Payments          All transactions, refunds, failures
   ├── Pricing Plans     Edit tiers, Stripe IDs
   └── Coupons           Promo codes (future)

OPERATIONS              (keeping the platform healthy)
   ├── System Health     Live status of Stripe / Groq / Email / DB
   ├── Cost Analysis     AI spend vs revenue per org (margin)
   ├── Audit Log         Who did what, when
   └── Announcements     Broadcast banners to all orgs

CONFIGURATION           (one home for all settings)
   ├── General           Branding, support contact, currency
   ├── API Keys          Stripe, Groq, SendGrid, S3 — masked + rotate
   ├── Email             SMTP settings, from-address, templates
   ├── Token Economy     Per-action costs, free allowance, trial length
   ├── Feature Flags     Global on/off toggles
   └── Maintenance       Read-only mode, scheduled downtime
```

---

## Page Specs

### 1. Command Center (home)

**Hero band** — three live counters across the top:
- **MRR** (with WoW delta arrow) — clickable → Subscriptions
- **Today's revenue** — clickable → Payments
- **Active orgs / Total orgs** — clickable → Organizations

**Action queue (left half)** — tasks that need a human:
- 🔴 Failed payments needing retry/refund (count)
- 🟡 New org signups awaiting approval (if approval gate enabled)
- 🟡 Add-on requests pending approval (current `OrgAddOn.REQUESTED`)
- 🟢 Trials ending in 3 days (upsell opportunity)
- 🔴 Orgs with token balance < 20 (churn risk)

**Right half** — live activity feed (last 50 events across the platform):
- New signups, payments, big token spends, suspicious activity
- Each row clickable → relevant org page

**Quick actions footer**:
- Global org search (cmd-K style)
- "Grant tokens to org" inline form
- "Refund a payment" by Stripe ID

### 2. Org Detail — "Customer 360"

Single page with tabs. Sticky header has org name, plan badge, token balance, quick action menu (Impersonate / Suspend / Add Note).

**Tab: Overview** — KPI grid: ARR, total spend, tokens used, active members, jobs posted, interviews completed, aptitude tests sent. Below: subscription card + recent activity timeline.

**Tab: Members** — All users in this org. Per-row: name, role, last login, status, "send password reset", "impersonate".

**Tab: Subscription** — Current plan, next billing date, Stripe links. Buttons: Upgrade/Downgrade, Cancel, Pause, Extend trial.

**Tab: Payments** — All Payment rows for this org. Refund button per row.

**Tab: Tokens** — Balance, full transaction history, comp-tokens form with required note.

**Tab: Notes** — Internal-only sticky notes for the support team (chronological).

**Tab: Activity** — Audit log filtered to this org.

### 3. System Health

Cards stacked: **Stripe** (✓ key valid, last webhook seen, today's events), **Groq** (✓ key valid, last 24h tokens, est. cost), **Email** (last send, today's volume), **Database** (size, connection pool), **AI Worker Queue** (depth, last error).

Each card has its own "Test connection" button. Recent errors panel with traceback expand.

### 4. Configuration (tabbed)

**General** — App name, logo, primary color, support email, currency, time zone.

**API Keys** — Stripe (public + secret + webhook), Groq, SendGrid (or SMTP host/port/user/pass), S3 (key/secret/bucket/region), Sentry DSN. All secrets shown as `••••XXXX` with a "Reveal/Rotate" button. Each has its own "Test" button.

**Email** — Default from-address, reply-to, template editor for: signup welcome, password reset, invite, low-token warning, payment failed.

**Token Economy** — Per-action costs (already exists), free trial tokens, trial length days, token pack pricing, addon pricing.

**Feature Flags** — Global on/off for: AI Interview, Aptitude, LinkedIn Leads, Bulk Email, Stripe Payments. Used to kill broken features without deploy.

**Maintenance** — Toggle "Read-only mode" (blocks writes, shows banner), schedule next downtime window, post-deploy notes.

### 5. User Cross-Org Search

Search box → autocomplete by name/email. Click → user detail showing all orgs they're a member of, recent actions, button to impersonate or send password reset.

---

## Quick Actions Available Everywhere

| Action | Where | Effect |
|---|---|---|
| Global search | Cmd-K bar in top of every super admin page | Search orgs, users, payments |
| Impersonate | Org or user detail | Logs in as that user; banner shows "Impersonating X — exit" |
| Comp tokens | Org detail Tokens tab | Grant tokens with reason (audited) |
| Refund | Payment row | Stripe refund + audit log |
| Suspend org | Org detail header | Blocks all user logins for that org |
| Add admin note | Org detail | Sticky note visible to other staff |
| Resend webhook | System Health | Manually re-trigger Stripe webhook |

---

## Models added

| Model | Purpose |
|---|---|
| `AdminNote` | Sticky notes on an org for support team |
| `ImpersonationLog` | Audit who impersonated whom |
| `Announcement` | Banner shown across all org dashboards |
| `MaintenanceMode` (singleton) | Read-only mode toggle |

---

## What stays in `.env` (immutable)

```bash
SECRET_KEY=...                    # Django session signing
DATABASE_URL=postgres://...
DEBUG=False
ALLOWED_HOSTS=talvetta.vrixlabs.com
REDIS_URL=redis://...             # if used

# Bootstrap fallbacks ONLY — overridden by DB if set there
STRIPE_SECRET_KEY=sk_...
STRIPE_PUBLIC_KEY=pk_...
STRIPE_WEBHOOK_SECRET=whsec_...
GROQ_API_KEY=gsk_...
GROQ_MODEL=llama-3.3-70b-versatile
```

Everything else lives in `PlatformConfig` (DB) so the super admin can change values without a deploy. The Configuration screen shows which source is currently active (`from .env` vs `from DB`).

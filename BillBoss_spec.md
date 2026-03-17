# BillBoss — Restaurant Bill Splitting App
## Revised Specification v1.1

---

## Product Overview

BillBoss is a real-time restaurant bill splitting PWA for groups. One **BillBoss** scans the final bill, others join via QR code to claim items, pay via iDEAL payment links, and BillBoss pays the waiter once all payments are confirmed.

**Target users:** Groups in restaurants (NL/EU focus), 2–12 people, no manual splits.
**MVP scope:** Web app (PWA), no native app. iDEAL via Mollie.

---

## Key Features

### 1. Session Creation (BillBoss)
- **Home screen:** Single action — enter your name + session description, press **"Start Session"**. No image upload, no join option, no session ID input on this screen.
- Session created → user becomes **BillBoss** (role name, replaces "BillBoss")
- **BillBoss screen shows:**
  - Name + role "BillBoss" in large text at top
  - Generated QR code for friends to scan + copyable join link
  - Bill upload area: upload image or take photo with camera
- Scan bill photo → AI (OCR + LLM) extracts: items, quantities, prices, service charge, tax fields
- **Confidence scoring per item** — low-confidence items highlighted for BillBoss review
- **Manual edit UI** for all parsed items (add, remove, rename, adjust price)
- **Manual entry fallback** — BillBoss can skip scan and enter items by hand
- Live parsed item list visible to all participants immediately

### 2. Participant Join (PayFriend)
- Friend scans QR code or opens join link
- **Friend join screen:** Enter name → press **"Connect to BillBoss for {session name}"**
- After connecting, **PayFriend screen shows:**
  - Friend's name + role "PayFriend" in large text at top
  - Same QR code as BillBoss has (for convenience, to share further)
  - Live bill items to claim
- No login, no account — UUID-based identity per session

### 3. Item Claiming
- Checkbox per item: "I ordered this"
- **Split item support** — multiple people can claim a share of one item (e.g. shared pizza, bottle of wine); cost divided equally among claimants
- Real-time sync: all participants see who claimed what
- **Conflict resolution:** BillBoss has override rights to assign or reassign any item
- **Unclaimed items:** BillBoss assigns manually before finalisation

### 4. BillBoss Role Transfer
- BillBoss can nominate another participant to become BillBoss
- **Designee must explicitly accept** the role before transfer completes
- If designee rejects or does not respond within 2 minutes, BillBoss role stays with original
- Useful when the original BillBoss needs to leave early

### 5. Tip & Finalization
- **Per-participant tip:** Each participant sets their own tip amount (€ or %)
- **Tip scoreboard toggle:** Participants can opt-in or out of having their tip shown on the final scoreboard
- BillBoss can add a global minimum tip floor (optional)
- Auto-calculate totals per person: items + personal tip
- Final totals visible to all before payment links are sent

### 6. Payments via iDEAL (Mollie)
- Generate individual iDEAL payment links per participant via Mollie API
- Links sent in-app (copyable) or via native share sheet
- **Payment verification:** Mollie webhooks update status in real-time (Pending → Paid)
- **Backcheck polling:** In addition to webhooks, server polls Mollie every 60s as safety net for missed webhooks
- BillBoss sees live status board: all participants' payment status
- Manual override: BillBoss can mark someone as "Paid cash" or "Skip"
- Once all non-skipped participants show Paid → BillBoss unlocks "Pay waiter ✅"

### 7. End-of-Session Scoreboard 🎉
Triggered automatically when all payments complete (tips included in final payment).

A fun animated scoreboard reveals:
- **Rankings** by tip amount (opt-in participants only)
- **Funny tags** assigned based on behaviour:

| Tag | Condition |
|-----|-----------|
| 💸 Big Spender | Highest total bill |
| 🧮 Penny Pincher | Lowest tip (opt-in) |
| 🦁 Generous Lion | Highest tip (opt-in) |
| 🥷 Silent Saver | Claimed fewest items |
| 🍕 Food Commander | Claimed most items |
| ⚖️ The Fair One | Closest to average tip % |
| 🚀 Speed Payer | First to complete iDEAL payment |
| 🐢 Last Minute | Last to pay |
| 👑 BillBoss | The one who organised it all |

- Tags are lighthearted, never negative (no "cheapskate" etc.)
- Scoreboard is shareable as image (screenshot-friendly layout)
- Session summary: total bill, total tips collected, time taken

---

## Edge Cases

| Scenario | Handling |
|----------|----------|
| Unclaimed items | BillBoss assigns before finalisation; blocked from proceeding until resolved |
| Item dispute | BillBoss has override; simple dispute flag participants can raise |
| OCR fails / bad photo | Retry scan option + full manual entry fallback |
| Low OCR confidence | Items highlighted in amber; BillBoss must confirm or correct |
| Session timeout | 3-hour session with 15-minute warning; extendable by BillBoss |
| Payment fails | Participant can retry; BillBoss can resend link or mark as cash |
| BillBoss leaves | Transfer flow (see §4); if no transfer, session freezes until resolved |
| Split item, one person leaves | Their share redistributed to remaining claimants or absorbed by BillBoss |
| Service charge on bill | Parsed as separate line item, shown explicitly, not merged with tip |

---

## User Flow

```
BillBoss                          PayFriends
───────────────────────────────────────────────────────
Create session
Generate QR + link ──────────────► Join via QR/link
Scan bill (OCR)
Review + correct items ──────────► View live items
                                   Claim items / splits
Resolve unclaimed items ◄────────► Claim conflicts flagged
                                   Set personal tip amount
                                   Toggle tip scoreboard opt-in
Review final totals ─────────────► View own total (items + tip)
Send iDEAL links ────────────────► Receive payment link
Watch status board ◄─────────────  Complete iDEAL payment
[All paid] ✅
Pay waiter
                                   🎉 Scoreboard revealed
```

---

## Tech Stack

| Component | Technology | Rationale |
|-----------|-----------|-----------|
| Frontend | React PWA | QR scanner (ZXing), WebSocket live sync, shareable scoreboard |
| Backend | Node.js + Supabase | Sessions, Supabase Realtime for live sync, Postgres |
| Bill OCR | Google Vision API + Gemini/Claude | Item extraction with confidence scores |
| Payments | Mollie API | iDEAL payment links, webhooks, NL-native |
| Storage | Supabase Postgres | Session-scoped, expires 3h |
| Hosting | Vercel (frontend) + Supabase (backend) | Free tier for MVP |

---

## API Endpoints

```
POST   /api/sessions                    → {sessionId, qrUrl, joinUrl}
POST   /api/sessions/:id/scan           → Upload photo → {items: [{name, qty, price, confidence}]}
PATCH  /api/sessions/:id/items          → Manual edit items
POST   /api/sessions/:id/transfer       → Nominate new BillBoss → {transferId}
POST   /api/sessions/:id/transfer/accept → Accept/reject BillBoss transfer
WS     /ws/:sessionId                   → Real-time: claims, tips, payment statuses
POST   /api/sessions/:id/finalize       → Lock items, collect tips → {totals: {userId: amount}}
POST   /api/payments/:sessionId         → Generate Mollie iDEAL links → {links: {userId: url}}
GET    /api/payments/:sessionId/status  → Aggregated payment statuses
POST   /api/payments/webhook            → Mollie webhook receiver
POST   /api/sessions/:id/mark-paid      → BillBoss manual cash/skip override
GET    /api/sessions/:id/scoreboard     → Final scoreboard data + tags
```

---

## Data Model

```json
Session {
  id: uuid,
  payBossId: uuid,
  payBossTransfer: {
    nomineeId: uuid,
    initiatedAt: timestamp,
    expiresAt: timestamp,
    status: "pending | accepted | rejected"
  } | null,
  participants: [{
    id: uuid,
    name: string | null,
    joinedAt: timestamp,
    tipAmount: number,
    tipOptIn: boolean
  }],
  items: [{
    id: uuid,
    name: string,
    qty: number,
    price: number,
    confidence: number,       // 0–1, OCR confidence
    claimedBy: [uuid],        // multiple = split
    splitCount: number
  }],
  serviceCharge: number | null,
  payments: {
    [userId]: {
      amount: number,
      molliePaymentId: string,
      status: "pending | paid | cash | skipped",
      paidAt: timestamp | null
    }
  },
  status: "active | finalized | completed | expired",
  createdAt: timestamp,
  expiresAt: timestamp       // createdAt + 3h
}
```

---

## MVP Timeline (1 dev, 4 weeks)

| Week | Milestone |
|------|-----------|
| 1 | Session creation, QR join, real-time WebSocket sync, manual item entry UI |
| 2 | OCR scan + confidence UI + manual correction; item claiming + splits |
| 3 | Tip per participant + opt-in toggle; Mollie iDEAL integration + webhook + polling backcheck |
| 4 | BillBoss transfer flow; scoreboard + tags; testing, PWA polish, deploy |

**Critical path:** OCR accuracy is the highest risk. Manual entry fallback must be production-ready by end of Week 1 so OCR can slip without blocking Week 3+.

---

## Monetization

- **Free:** Up to 5 participants
- **Pro:** €1.99/month — unlimited participants, session history, analytics
- **Platform fee:** 0.5% on processed payments via Mollie Connect (optional, disclosed to users)
- **Restaurant partnerships:** QR codes pre-placed on tables (future)

---

## Success Metrics (MVP)
- 100 sessions/week within 4 weeks of launch
- 90% session completion rate (all items claimed + all paid)
- OCR auto-parse accuracy ≥ 85% (items correctly extracted without manual correction)
- Average session time under 8 minutes from scan to BillBoss confirmation

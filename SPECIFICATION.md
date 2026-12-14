# Kudos System — Specification

| | |
|---|---|
| **Status** | Approved — version 2.1, after architect review |
| **Author** | Graduate Developer, Datacom (architect role) |
| **Date** | 14 December 2026 (first draft 10 December 2026) |
| **Feature** | Public peer recognition on the internal employee portal |
| **Builds on** | Version 1, the AI-generated draft from the initial prompt |
| **Repository** | <https://github.com/Bructi/kudos> |

This document is the source of truth for the Kudos feature. The code in this
repository was written from it. Where the code and this document disagree, the
document wins and the code is the bug.

### Revision history

| Version | Date | Change | By |
|---|---|---|---|
| 1 | 10 Dec 2026 | First draft from the initial prompt. Stories, happy path, no failures | AI assistant |
| 2 | 12 Dec 2026 | Moderation added (US-07 to US-10), schema fields, edge cases, error shape, security, plan. Reviewed line by line | Architect |
| 2.1 | 14 Dec 2026 | Added non-functional targets (§3.4), lifecycle (§4.3), decision log (§4.10), risks and test map (§5). Wording fixed where it did not match the built code | Architect |

---

## 1. Problem and goal

The request from the business was one sentence: *"We need a way for people to
give kudos to each other."*

That sentence hides a lot. This specification turns it into something we can
build, test and defend. The goal is a small, safe feature that lets a person
thank a colleague in public, and lets an administrator remove thanks that
should not be public.

### Why it matters

- Recognition is cheap to give and expensive to fake. It must feel personal, so
  a short written message is required, not just a click.
- The feed is public inside the company. Anything public needs moderation, and
  moderation needs a trail that survives deletion.
- Wrong kudos (spam, abuse, duplicates) damage trust faster than no kudos at all.

### Scope

**In scope:** sign-in, choosing a colleague, writing and submitting kudos, the
public feed, reporting, administrator moderation (hide, restore, delete, audit
log), input validation, error handling, responsive layout.

**Out of scope (this version):** notifications by email or chat, reactions and
comments on kudos, points or badges, team and department filters, public
internet access, mobile apps, single sign-on. Each of these is a reasonable next
step and each needs its own specification.

### 1.1 Words used in this document

| Word | Means here |
|---|---|
| Kudos (plural and singular) | One message of thanks, from one employee to one colleague |
| Feed | The public, read-only list of visible kudos |
| Hide | Take a kudos off the feed and keep the row. Reversible |
| Restore | Make a hidden kudos visible again |
| Delete | Remove the row for good. Only the audit copy stays |
| Report | An employee asking an administrator to look at a kudos. Not a downvote |
| Moderation log | Append-only table of every hide, restore and delete |
| Session | The signed cookie that says who is signed in |

---

## 2. Roles

| Role | Can do | Cannot do |
|---|---|---|
| Employee (signed in) | Read the feed, send kudos, report a kudos, see the colleague list | Hide, restore or delete anything, see hidden kudos, see the report queue |
| Administrator | Everything an employee can do, plus hide, restore and delete kudos and review reports | Change another user's account, see passwords |
| Anonymous visitor | See the sign-in page | Call any data endpoint |

Administrator is a role on the user record (`role = 'admin'`), not a separate
account type. One person can hold both roles.

---

## 3. Functional requirements

### 3.1 User stories

#### US-01 — Sign in
*As an employee, I sign in with my work email and password, so that my kudos are
attributed to me and only company people can read the feed.*

Acceptance criteria:
- [x] The sign-in page is the only thing shown when nobody is signed in.
- [x] A correct email and password start a session and show the dashboard.
- [x] A wrong password and an unknown email give the **same** message and status,
      so the page cannot be used to discover who has an account.
- [x] Signing out ends the session; the back button does not restore the feed.
- [x] A request to any data endpoint without a session returns `401`.

#### US-02 — Choose a colleague
*As an employee, I pick the person I want to thank from a list, so that a kudos
cannot be sent to an address that does not exist.*

Acceptance criteria:
- [x] The list shows all other users by name, sorted by name.
- [x] I cannot choose myself.
- [x] The list does not show email addresses, roles or any private field.
- [x] An unknown or deleted user id is refused by the server, not only by the
      browser.

#### US-03 — Write the message
*As an employee, I write a short message of appreciation, so that the thanks says
what the person did and why it mattered.*

Acceptance criteria:
- [x] The field accepts 2 to 500 characters after trimming.
- [x] A live counter shows how many characters I have used.
- [x] Empty or whitespace-only text is refused with a clear message.
- [x] More than 500 characters is refused before the request is sent, and the
      server refuses it as well.

#### US-04 — Submit the kudos
*As an employee, I submit my kudos and see it appear at the top of the feed.*

Acceptance criteria:
- [x] A valid kudos is stored and returned with its id and timestamp.
- [x] The feed shows it at the top without a page reload.
- [x] The form clears after a successful send and shows a short confirmation.
- [x] A failed send keeps my text in the box and shows the reason.
- [x] The button cannot be pressed twice while a send is in flight.

#### US-05 — Read the feed
*As an employee, I see recently submitted kudos on the dashboard, newest first.*

Acceptance criteria:
- [x] Only visible kudos appear. Hidden and deleted kudos never appear.
- [x] Each card shows sender name, recipient name, the message and a relative
      time ("4 minutes ago") with the exact time on hover.
- [x] The page shows 10 items per request, then a "Show older kudos" button
      loads the next page. The API default is 20 and the maximum is 50.
- [x] The total count of visible kudos is shown.
- [x] An empty feed shows a friendly message, not a blank area.

#### US-06 — Report a kudos
*As an employee, I can report a kudos that upsets me, so that an administrator
sees it without me having to name myself in public.*

Acceptance criteria:
- [x] Reporting asks for an optional reason and confirms the report.
- [x] The same person cannot report the same kudos twice.
- [x] A reported but still visible kudos stays on the feed until an
      administrator acts. Reporting is not a downvote.
- [x] The reporter's name is stored for the administrator but never shown in the
      feed.

#### US-07 — Hide inappropriate kudos (moderation story)
*As an administrator, I can hide a kudos message, so that it disappears from the
public feed at once while the record stays for review.*

Acceptance criteria:
- [x] Only an administrator can hide. An employee gets `403`.
- [x] Hiding sets the kudos invisible and records who hid it, when, and why.
- [x] A hidden kudos disappears from the feed on the next load.
- [x] Hiding is reversible: the record and its text are kept.
- [x] Hiding an already hidden kudos returns `409` and changes nothing.
- [x] Every hide writes a row to the moderation log.

#### US-08 — Restore a kudos
*As an administrator, I can undo a hide when a report was mistaken.*

Acceptance criteria:
- [x] Restoring makes the kudos visible again and clears the moderation fields.
- [x] Open reports on that kudos are closed as dismissed.
- [x] The log keeps both the hide and the restore rows.
- [x] A second restore returns `409`.

#### US-09 — Delete a kudos
*As an administrator, I can delete a kudos permanently when hiding is not enough.*

Acceptance criteria:
- [x] Only an administrator can delete.
- [x] Deleting removes the kudos from the feed and from the database.
- [x] The moderation log keeps a copy of the deleted text, the administrator and
      the reason, so evidence is never lost with the row.
- [x] Reports attached to the deleted kudos are removed with it.
- [x] The browser asks for confirmation before the request is sent.

#### US-10 — Review queue
*As an administrator, I open one list of hidden and reported kudos, so that I do
not have to search the feed for problems.*

Acceptance criteria:
- [x] The list shows hidden kudos and kudos with at least one open report.
- [x] Each item shows sender, recipient, text, state, report count and reason.
- [x] Only the actions that make sense are offered (hide when visible, restore
      when hidden).
- [x] An employee calling this endpoint gets `403`.
- [x] An empty queue says so.

#### US-11 — Responsive design
*As an employee on a phone, I can read the feed and send kudos without zooming.*

Acceptance criteria:
- [x] Two columns above 860 px, one column below.
- [x] Tap targets are at least 40 px high.
- [x] Long words and URLs in a message wrap instead of stretching the layout.
- [x] The page works at 320 px wide.

#### US-12 — Clear errors
*As a user, I am told what went wrong and what to do next, in plain words.*

Acceptance criteria:
- [x] Every failure has a short message a person can act on.
- [x] The field at fault is marked in the response (`error.field`).
- [x] A server error never shows a stack trace or SQL to the browser.
- [x] Messages are shown in the page (not only in an alert) for the compose form.

### 3.2 Business rules

| Rule | Value | Reason |
|---|---|---|
| Message length | 2–500 characters after trimming and collapsing spaces | Short enough to read in a card, long enough to be real |
| Self-kudos | Refused | Thanking yourself is not recognition |
| Links | Refused | First spam vector on public text fields |
| Blocked words | Small built-in list | First pass only; administrators do the real work |
| Duplicate | Same sender, same recipient, same text (ignoring case and punctuation) within 24 hours → `409` | Stops double submits and copy-paste spam |
| Rate limit | 10 kudos per sender per hour → `429` | Stops a flood without blocking normal use |
| Report limit | One report per user per kudos | Stops report spam |
| Feed size | 10 per page, 50 maximum | Protects the database and the page |

### 3.3 Edge cases and how they are handled

| Edge case | Behaviour |
|---|---|
| Whitespace-only message | `422 validation_error` |
| Exactly 500 characters | Accepted |
| 501 characters | `422`, message names the limit |
| Emoji and accents in the message | Accepted; stored as NFC UTF-8; counted as characters |
| Same message to a different colleague | Allowed. The duplicate rule is per pair |
| Duplicate of a kudos an admin hid | Refused. Hidden rows still count |
| Double click on Send | Second request hits the duplicate rule or the rate limit; the button is also disabled |
| Recipient deleted between page load and submit | `404 not_found` with a plain message |
| Signed-in user deleted mid-session | Session is cleared on the next request, `401` returned |
| Employee calls an admin endpoint directly | `403 forbidden`, no data returned |
| Unknown kudos id | `404 not_found` |
| Reporting a hidden kudos | `404` — it is not public any more |
| Message contains `<script>` | Stored as text; the front end inserts it with `textContent`, so it renders as characters, never as markup |
| Message contains a very long word | Wrapped by CSS, no horizontal scroll |
| Body that is not JSON | `415 unsupported_media_type` (this is also the CSRF guard) |
| Payload over 32 KB | `413`, refused before the app reads it |
| Database locked or broken | `500 server_error`, generic message, full traceback in the log |
| Two admins hide the same kudos at once | First one wins, second gets `409` |
| JSON body that is an array or a string | `400 invalid_json`, refused before any rule runs |
| Session cookie removed by hand | Next request returns `401`; the page shows sign-in again |

### 3.4 Non-functional requirements

These are the numbers a reviewer can check, not wishes.

| Area | Target | How it is met |
|---|---|---|
| Feed latency | Page one under 100 ms for 100,000 kudos | Index `(is_visible, created_at DESC, id DESC)`; one joined query per page; no N+1 |
| Page weight | Under 60 KB total, no third-party requests | Hand-written CSS and JS, no fonts, no CDN |
| Response headers | All security headers on every response | `after_request` hook in `app.py` |
| Payload limit | 32 KB per request, 500 characters per message | `MAX_CONTENT_LENGTH`, `clean_message` |
| Cache | API responses are `no-store` | Set in `after_request` for `/api/*` |
| Availability | Bad input never returns `500` | One error handler per exception type; `422`, `403`, `409`, `429` carry meaning |
| Accessibility | Keyboard only, visible focus, 4.5:1 contrast, labelled fields, `role="alert"` for errors | Static review of `index.html` and `styles.css` |
| Screen sizes | 320 px to 1440 px, one column below 860 px | Fluid layout with `clamp()`; checked at 660 px and full width |
| Test signal | 19 automated tests, no network, no shared state | One temporary database per test |
| Restart safety | A restart loses no data and no session | SQLite on disk, stateless signed cookie |

---

## 4. Technical design

### 4.1 Stack

| Layer | Choice | Why |
|---|---|---|
| Server | Python 3.12 + Flask 3 | Small surface, easy for any Datacom developer to read, no build step |
| Database | SQLite (WAL mode) | Zero setup for an internal tool at this size; the schema ports to PostgreSQL without change |
| Front end | Plain HTML, CSS and JavaScript | One page, no bundler, no framework to keep patched |
| Sessions | Flask signed cookie, `HttpOnly`, `SameSite=Lax` | No session table to maintain; stateless restarts |
| Tests | `unittest` + Flask test client | Runs with the standard library |

### 4.2 Architecture

```
Browser (static/index.html, app.js, styles.css)
        |  fetch JSON, session cookie
        v
Flask routes (app.py)  -- validation -->  moderation.py
        |                                      |
        |  SQL (parameterised)                 |  rules: length, blocklist,
        v                                      |  duplicates, rate limit
SQLite: users, kudos, kudos_reports, moderation_log
```

Three source files, each with one job:
- `app.py` — HTTP routes, session, permissions, response shape, logging.
- `moderation.py` — text rules and the queries that support them. Pure functions
  where possible, so they are easy to test.
- `db.py` — schema, connection, demo seed.

### 4.3 Database schema

```sql
CREATE TABLE users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL,
    email         TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT    NOT NULL,          -- werkzeug scrypt hash, never a raw password
    role          TEXT    NOT NULL DEFAULT 'employee'
                          CHECK (role IN ('employee', 'admin')),
    created_at    TEXT    NOT NULL           -- ISO 8601 UTC
);

CREATE TABLE kudos (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    sender_id             INTEGER NOT NULL REFERENCES users(id),
    recipient_id          INTEGER NOT NULL REFERENCES users(id),
    message               TEXT    NOT NULL,
    message_normalised    TEXT    NOT NULL,  -- for duplicate detection
    created_at            TEXT    NOT NULL,
    is_visible            INTEGER NOT NULL DEFAULT 1 CHECK (is_visible IN (0, 1)),
    moderated_by          INTEGER REFERENCES users(id),
    moderated_at          TEXT,
    reason_for_moderation TEXT,
    CHECK (sender_id <> recipient_id),
    CHECK (length(message) BETWEEN 1 AND 500)
);

CREATE TABLE kudos_reports (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kudos_id    INTEGER NOT NULL REFERENCES kudos(id) ON DELETE CASCADE,
    reporter_id INTEGER NOT NULL REFERENCES users(id),
    reason      TEXT    NOT NULL DEFAULT '',
    status      TEXT    NOT NULL DEFAULT 'open'
                        CHECK (status IN ('open', 'actioned', 'dismissed')),
    created_at  TEXT    NOT NULL,
    UNIQUE (kudos_id, reporter_id)
);

CREATE TABLE moderation_log (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    kudos_id         INTEGER NOT NULL,       -- no foreign key on purpose
    action           TEXT    NOT NULL CHECK (action IN ('hide', 'restore', 'delete')),
    admin_id         INTEGER NOT NULL REFERENCES users(id),
    reason           TEXT    NOT NULL DEFAULT '',
    message_snapshot TEXT    NOT NULL DEFAULT '',
    created_at       TEXT    NOT NULL
);
```

Relationships: one user writes many kudos (sender), one user receives many kudos
(recipient), one kudos has many reports, one kudos has many log rows.
`moderation_log` deliberately has **no** foreign key to `kudos`, so deleting a
kudos cannot delete the evidence of what it said.

Indexes: `(is_visible, created_at DESC, id DESC)` for the feed,
`(recipient_id, created_at)` and `(sender_id, created_at)` for the rate limit and
future filters, `(status, kudos_id)` for the report queue.

**Lifecycle of one kudos.** The four moderation fields are what make the states
possible. A kudos is never in two states at once:

| State | `is_visible` | `moderated_by` | `moderated_at` | `reason_for_moderation` | Visible on the feed |
|---|---|---|---|---|---|
| New | `1` | `NULL` | `NULL` | `NULL` | Yes |
| Reported, not acted on | `1` | `NULL` | `NULL` | `NULL` | Yes — a report alone changes nothing |
| Hidden | `0` | admin id | time | text, may be empty | No |
| Restored | `1` | `NULL` | `NULL` | `NULL` | Yes, and open reports become `dismissed` |
| Deleted | row gone | — | — | — | No; the snapshot lives in `moderation_log` |

Transitions: new → hidden → restored → hidden again (allowed), and any state →
deleted. Restoring clears the three moderation fields on purpose: the history of
who hid it lives in the log, not in the row, so the row cannot drift out of step
with the log.

### 4.4 API endpoints

All endpoints return JSON. All data endpoints need a session cookie. Every
state-changing call must send `Content-Type: application/json`.

| Method | Path | Who | Purpose | Success | Failures |
|---|---|---|---|---|---|
| GET | `/api/me` | any | Who am I | `200 {user}` | `401` |
| POST | `/api/login` | any | Start a session | `200 {user}` | `401`, `415`, `422` |
| POST | `/api/logout` | any | End the session | `200 {ok}` | — |
| GET | `/api/users?q=` | employee | Colleague list, never yourself | `200 {users}` | `401` |
| GET | `/api/kudos?page=&per_page=` | employee | Visible feed, newest first | `200 {items, page, page_size, total, has_more}` | `401` |
| POST | `/api/kudos` | employee | Create a kudos | `201 {kudos}` | `401`, `404`, `409`, `415`, `422`, `429` |
| POST | `/api/kudos/<id>/report` | employee | Report a kudos | `201 {ok}` | `401`, `404`, `409` |
| POST | `/api/kudos/<id>/hide` | admin | Hide with an optional reason | `200 {kudos}` | `401`, `403`, `404`, `409` |
| POST | `/api/kudos/<id>/restore` | admin | Make visible again | `200 {kudos}` | `401`, `403`, `404`, `409` |
| DELETE | `/api/kudos/<id>?reason=` | admin | Delete for good, keep the audit row | `204` | `401`, `403`, `404` |
| GET | `/api/admin/flagged` | admin | Hidden and reported kudos | `200 {items}` | `401`, `403` |
| GET | `/healthz` | any | Liveness check | `200 {status}` | — |

Examples:

```http
POST /api/kudos
Content-Type: application/json
{"recipient_id": 2, "message": "Thanks for staying late to fix the release script."}

201 Created
{"kudos": {"id": 7, "message": "Thanks for staying late to fix the release script.",
           "created_at": "2026-12-14T09:20:11+00:00", "is_visible": true,
           "sender": {"id": 1, "name": "Alice Nguyen"},
           "recipient": {"id": 2, "name": "Bob Patel"}}}
```

```json
{"error": {"code": "duplicate",
           "message": "You already sent this message to this colleague in the last 24 hours."}}
```

Error codes: `unauthenticated`, `forbidden`, `not_found`, `validation_error`,
`invalid_json`, `invalid_credentials`, `duplicate`, `rate_limited`,
`already_hidden`, `already_visible`, `already_reported`,
`unsupported_media_type`, `server_error`.

Request rules, in order of application:

1. Session cookie present and the user still exists → else `401`.
2. `Content-Type: application/json` on every `POST` and `DELETE` → else `415`.
3. Body is a JSON object → else `400 invalid_json`.
4. Role allows the route → else `403`.
5. The kudos, recipient or user exists → else `404`.
6. Field rules from §3.2 → else `422`.
7. State conflict (already hidden, already reported) → else `409`.

Reading the order matters: an employee who calls an admin route gets `403`, not
`404`, so the response never confirms that a hidden kudos exists.

### 4.5 Front end components

```
<body>
├─ header .topbar            brand, signed-in name, Sign out
├─ #login-view .card         email, password, error line, demo hint
└─ #app-view (hidden until signed in)
   ├─ .compose .card         select colleague, textarea, counter, Send, messages
   ├─ .feed                  count, list of .kudos cards, Show older, empty state
   └─ #admin-panel .card     admin only: flagged list with Hide / Restore / Delete
```

Interactions:
- On load, `GET /api/me`. Success shows the dashboard, failure shows sign-in.
- Send validates in the browser, then posts JSON, then reloads page 1 so the new
  card appears at the top.
- "Show older kudos" increments the page and appends, so the scroll position is
  kept.
- Admin cards offer only the actions that fit the state. Each action asks for a
  reason where the audit log needs one.
- All text reaches the page through `textContent`, so messages cannot inject
  markup.

### 4.6 Security

| Concern | Control |
|---|---|
| Authentication | Password checked with werkzeug's scrypt hash. One message for wrong password and unknown email. Session id is a signed cookie, `HttpOnly`, `SameSite=Lax`, not readable by JavaScript |
| Session fixation | `session.clear()` before a new user id is written |
| Authorization | `login_required` and `admin_required` decorators on every route; the role is read from the database on each request, not from the cookie |
| CSRF | Every state change needs `application/json`, which a plain cross-site form cannot send, plus `SameSite=Lax` |
| XSS | No `innerHTML` with user data anywhere in `app.js`; strict CSP (`script-src 'self'`, no inline) |
| SQL injection | Every query is parameterised. No string-built SQL |
| Clickjacking | `X-Frame-Options: DENY` and CSP `frame-ancestors` via `default-src 'self'` |
| MIME sniffing | `X-Content-Type-Options: nosniff` |
| Payload abuse | `MAX_CONTENT_LENGTH` 32 KB, message capped at 500 characters |
| Secrets | `SECRET_KEY` from the environment, never committed; demo passwords are documented as demo only |
| Data exposure | `/api/users` and `/api/me` return name and role only — no email, no hash |
| Abuse | Per-user rate limit and duplicate rule; every moderation action logged |
| Logging | Request line with method, path, status, duration and email; failed sign-ins logged. Passwords and message text are not logged except as the audit snapshot |

Known limits, stated honestly: the blocklist is small and easy to beat; there is
no multi-factor sign-in; there is no audit for reads.

### 4.7 Performance

- The feed query uses the `(is_visible, created_at DESC, id DESC)` index, so page
  one stays fast as the table grows.
- Pagination is offset-based, capped at 50 per page. For very large volumes this
  should become cursor-based (`created_at, id`), which the index already supports.
- One query per page of the feed, joined to `users` twice. No N+1.
- Counts for the moderation queue are a correlated subquery limited to the 100
  newest flagged rows.
- API responses send `Cache-Control: no-store`; static files are served by Flask
  and can be cached by the browser.
- WAL mode keeps readers from blocking the writer.

### 4.8 Error handling and logging

- One exception type per category: `ApiError` for handled API failures,
  `ValidationError` for text rules, `sqlite3.Error` for storage. All are turned
  into the same JSON shape.
- HTTP status carries the meaning: `422` is the caller's fault and fixable,
  `403` is permission, `409` is a conflict with existing data, `429` is too fast,
  `500` is ours.
- Expected failures log one line. Unexpected failures log `logger.exception`,
  which includes the traceback.
- Each request logs method, path, status, duration in ms, and the email of the
  signed-in user. Admin actions log the kudos id and the reason.
- Moderation is also written to the database, so the trail survives log rotation
  and can be read by a person.

### 4.9 Accessibility and responsive design

- Landmarks (`header`, `main`), one `h1` per view, labelled form fields.
- Errors use `role="alert"`, success uses `role="status"`.
- Focus styles are visible; the compose form moves focus to the field at fault.
- Colour contrast is at least 4.5:1 for body text.
- Layout is fluid with `clamp()`, and collapses to one column below 860 px.
- Tap targets are at least 40 px high. The layout is checked at 320 px, 660 px
  and full width.

### 4.10 Decisions and rejected alternatives

A decision with no reason is a rumour. These are the choices a reviewer is most
likely to question.

| Decision taken | Alternatives rejected | Why |
|---|---|---|
| Soft hide with `is_visible` plus a separate audit table | `DELETE` only; a `status` text column | Soft hide is reversible and cheap. A status column attracts more states than the feature needs, and the audit table is needed for delete anyway |
| `moderation_log` with no foreign key and a text snapshot | Foreign key with `ON DELETE SET NULL` | The evidence must outlive the row. A snapshot is the only way to answer "what did it say" after a delete |
| Reports are private and capped at one per user | Public downvotes, Like/Dislike counts | Public counts turn recognition into a popularity contest and let one person remove a kudos |
| JSON-only bodies plus `SameSite=Lax` for CSRF | CSRF tokens in a hidden field and a session store | No forms, no HTML posts. A cross-site form cannot send `application/json`, so the guard is one check in one place. A token would add state for no extra protection here |
| Signed cookie sessions | Server-side session table | Stateless restarts, one less table, and the cookie carries only a user id |
| Flask with plain HTML/CSS/JS | React, Django, FastAPI | The feature is one page. A build step and a framework add maintenance and no user value at this size |
| SQLite with WAL | PostgreSQL | Zero setup for an internal tool at this size. The schema and queries port over when one server is not enough |
| Offset pagination capped at 50 | Cursor pagination from day one | The feed is small. The index already supports a cursor switch later |
| Small blocklist, human review | A large word list, or an outside moderation service | A list that nobody maintains gives false confidence. The administrator is the real control |
| Messages only, no reactions or points | Likes, badges, leaderboards | Not asked for. Each one adds schema, rules and a way to game the feature |

---

## 5. Implementation plan

| # | Task | Depends on | Done when |
|---|---|---|---|
| 1 | Schema and demo seed (`db.py`) | — | `python db.py` creates the four tables and six demo users |
| 2 | Text rules and queries (`moderation.py`) | 1 | Length, link, blocklist, duplicate and rate queries exist |
| 3 | App factory, sessions, security headers (`app.py`) | 1 | `/healthz` answers, headers present, `/api/me` returns `401` |
| 4 | Sign-in, sign-out, `/api/me` | 3 | Employee signs in; wrong password and unknown email match |
| 5 | Colleague list | 4 | List excludes the caller and shows no email |
| 6 | Create kudos with all rules | 2, 5 | Every rule in §3.2 covered by a test |
| 7 | Feed with pagination | 6 | Newest first, `has_more` correct, cap enforced |
| 8 | Report a kudos | 7 | One report per user, hidden kudos refuse reports |
| 9 | Admin hide and restore, audit log | 6 | Feed changes, log rows written, employee gets `403` |
| 10 | Admin delete with snapshot | 9 | Row gone, log row keeps text and reason |
| 11 | Moderation queue endpoint | 8, 9 | Hidden and reported items appear once |
| 12 | Front end: sign-in, compose, feed, admin panel | 4–11 | All states work in a browser; no `innerHTML` with user data |
| 13 | Responsive CSS and empty states | 12 | Works at 320 px and 1440 px |
| 14 | Test suite | 1–11 | 19 tests pass, covering auth, rules, moderation, pagination |
| 15 | README, `.gitignore`, `requirements.txt` | 14 | A new developer can run the project in two commands |
| 16 | Deployment notes | 15 | Steps for a WSGI server, environment variables, backups |

Dependencies in one line: schema → rules and app shell → auth → colleague list →
create → feed → report → hide/restore → delete → queue → front end → polish.

### Risks

| Risk | Likelihood | Impact | Mitigation in this version |
|---|---|---|---|
| A colleague is named in a cruel kudos | Medium | High | Report flow, administrator hide within minutes, audit copy of the text |
| Spam or a flood | Medium | Medium | Rate limit, duplicate rule, link ban, blocklist |
| Moderation is used to silence fair praise | Low | High | Every action is attributed and logged with a reason; the row survives a hide |
| Demo login reaches production | Low | High | Documented as demo only; production checklist in the README requires SSO |
| SQLite file corrupts or is lost | Low | High | WAL mode, one writer, backup step in the checklist |
| One administrator is unavailable | Medium | Medium | Any user with `role = 'admin'` can act; the role is a column, not a separate account |
| Growth beyond one server | Low | Medium | Indexed queries, capped pages, and a documented move to PostgreSQL |

### Test map (requirement → test)

| Requirement | Test in `tests/test_app.py` |
|---|---|
| US-01 sign-in and session | `test_feed_and_kudos_need_a_signed_in_user`, `test_bad_password_and_unknown_email_look_the_same`, `test_logout_ends_the_session` |
| US-02 colleague list | `test_unknown_recipient_is_refused`, `test_api_never_returns_a_password_hash_or_other_emails` |
| US-03, US-04 message and submit | `test_user_can_send_kudos_and_sees_it_in_the_feed`, `test_message_rules` |
| US-05 feed and pagination | `test_feed_is_paginated`, `test_page_size_is_capped` |
| US-06 report | `test_report_puts_kudos_in_the_admin_queue_once`, `test_hidden_kudos_cannot_be_reported` |
| US-07 hide | `test_admin_hide_takes_kudos_off_the_feed_and_keeps_the_reason`, `test_employee_cannot_moderate` |
| US-08 restore | `test_admin_can_restore_a_hidden_kudos` |
| US-09 delete with audit | `test_admin_delete_removes_the_kudos_but_keeps_the_audit_copy` |
| US-10 queue | `test_report_puts_kudos_in_the_admin_queue_once` |
| §3.2 duplicate and rate limit | `test_same_message_to_same_person_twice_is_refused`, `test_rate_limit_stops_a_flood` |
| §4.6 CSRF guard | `test_state_changing_calls_need_json` |
| §3.2 self-kudos | `test_kudos_to_yourself_is_refused` |

Every row above passes today: `python -m unittest discover -s tests` reports
`Ran 19 tests ... OK`. US-11 (responsive) and US-12 (error wording) are checked
by hand, in the browser, and are not yet automated.

### Testing strategy

- **Unit and API tests** (`tests/test_app.py`, 19 tests): a temp database per
  test, the real Flask test client, one test per rule and per failure status.
- **Manual browser pass** after each front-end change: sign in as employee, send,
  see it in the feed, report it, sign in as admin, hide, restore, delete, sign
  out. Two screen widths.
- **Not automated yet:** the browser pass above and load testing. A Selenium or
  Playwright suite is the next step before this grows more screens.

### Deployment considerations

- Run behind a WSGI server (`waitress` on Windows, `gunicorn` on Linux) — the
  Flask development server is not for production.
- Set `SECRET_KEY` (long and random) and `KUDOS_DB` (path outside the code
  folder). Set `KUDOS_HTTPS=1` behind TLS so the session cookie is `Secure`.
- Put the app behind the company identity proxy or replace the demo login with
  SSO before real use.
- Back up the SQLite file (or move to PostgreSQL if more than one app server is
  needed).
- Schema changes follow the additive rule: add columns with defaults, never
  rename in place. `PRAGMA foreign_keys = ON` is set per connection.
- Health check: `GET /healthz`.

---

## 6. Architect review log (what I changed from the AI draft, and why)

This is the part of the task that matters most. Version 1 was plausible and
incomplete. These are the edits I made, and the reasoning I can defend.

| # | Change | Why it was needed |
|---|---|---|
| 1 | **Added moderation as a first-class requirement** (US-07 to US-10) | The draft had no way to remove anything. A public feed without moderation is a liability, not a feature |
| 2 | **Added `is_visible`, `moderated_by`, `moderated_at`, `reason_for_moderation`** to `kudos` | Hiding must be reversible and attributable. A boolean alone cannot answer "who hid this, when, and why" |
| 3 | **Added `moderation_log` with a text snapshot, no foreign key** | `DELETE` would otherwise erase the evidence. Compliance questions arrive after the row is gone |
| 4 | **Added `kudos_reports`** and US-06 | Staff need a way to raise a problem that does not require a public argument. One report per user per kudos stops report spam |
| 5 | **Report is not a downvote** | Without this rule, reports would become a popularity contest and visible kudos would vanish on one click |
| 6 | **Hard-coded duplicate rule** (same pair, same text, 24 hours) | The draft had no duplicate handling at all. Double submits and copy-paste spam are the most common failure in a feed like this |
| 7 | **Rate limit of 10 per hour** | A well-meaning user can flood the feed with 200 kudos in a minute. The limit is generous for real use and stops that |
| 8 | **Banned links in messages** | First spam vector on any public text box, and easy to check |
| 9 | **Blocklist kept small and labelled as a first pass** | A long, unmaintained list gives false confidence. Human review is the real control; the list only catches the obvious |
| 10 | **Fixed the message field: 2–500, whitespace collapsed** | The draft said "max 500" and nothing else, so " " would have passed |
| 11 | **Self-kudos refused, in the schema and in the route** | Obvious gaming route. Enforced twice on purpose |
| 12 | **Pagination with a hard cap of 50** | The draft returned "the last 20 kudos" and never said what happens at 5000 |
| 13 | **Error shape and status codes written down** | The draft listed no failures. A front end cannot be built from a happy path alone |
| 14 | **CSRF decision documented, not hand-waved** | JSON-only bodies plus `SameSite=Lax` is a real control, and the reason must be written where the next developer can read it |
| 15 | **"No `innerHTML` with user data" as a rule** | Stops stored XSS at the source, with CSP as the second layer |
| 16 | **`/api/users` returns names only** | The draft returned full user records, including email. That is a data leak with no purpose |
| 17 | **Removed features the draft invented** (points, badges, reactions) | They were not asked for. Each one adds schema and rules that nobody reviewed. Kept as out of scope |
| 18 | **Made "hidden kudos cannot be reported" explicit** | Two rules met in the middle and the draft did not say which won |

### Prompt trail

1. Initial feature prompt (from the brief) → version 1 of the draft.
2. *"Add content moderation for administrators, including hide and delete, and
   think about spam, abuse and duplicate submissions"* → stories US-07 to US-10
   and the moderation fields.
3. *"Update the schema so moderation is reversible and attributable"* →
   `is_visible`, `moderated_by`, `moderated_at`, `reason_for_moderation`,
   `moderation_log`.
4. *"Write the acceptance criteria as checks a tester can run, including failure
   cases"* → §3.1 and §3.3.
5. Approval, then implementation in the order of §5.

---

## 7. Traceability against the task checklist

| Task checklist item | Where it is covered |
|---|---|
| User authentication and authorization | US-01, §2, §4.6 |
| User selection from a list of colleagues | US-02, `/api/users` |
| Kudos message creation and submission | US-03, US-04, `POST /api/kudos` |
| Public feed display of recent kudos | US-05, `GET /api/kudos` |
| Content moderation capabilities | US-07 to US-10, `is_visible` and friends |
| Input validation and error handling | §3.2, §3.3, §4.8 |
| Responsive design | US-11, §4.9 |
| Database schema with relationships | §4.3 |
| API endpoints and specifications | §4.4 |
| Frontend components and interactions | §4.5 |
| Security considerations | §4.6 |
| Performance considerations | §4.7 |
| Error handling and logging | §4.8 |
| Step-by-step development tasks | §5 |
| Dependencies between tasks | §5 table |
| Testing strategy | §5, `tests/test_app.py` |
| Deployment considerations | §5 |

---

## 8. Open questions for the business

These do not block this version. They change it, so they need an answer before
the next one.

1. **Anonymous kudos?** The current design always names the sender. Anonymous
   praise is popular and it makes moderation much harder.
2. **Reporting privacy.** Should the reported person ever learn who reported
   them? Current answer: no, never.
3. **Retention.** How long do deleted kudos stay in the audit log? Current
   answer: forever, until someone decides a period.
4. **Moderation service.** Replace the blocklist with a reviewed list or a
   vendor service? That is a cost decision.
5. **SSO.** Demo passwords must not reach production. Which identity provider?
6. **Visibility by team.** "Recent kudos from my team" was requested twice in
   review. It needs a team model that does not exist yet.

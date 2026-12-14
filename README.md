# Kudos

Public peer recognition for the internal employee portal. One page, one small
API, one SQLite file. It runs with two commands and no build step.

- **Repository:** <https://github.com/Bructi/kudos>
- **Specification:** [`SPECIFICATION.md`](SPECIFICATION.md) — read this first. The
  code was written from it, and §6 of that file lists what I changed from the
  first draft and why.
- **Stack:** Python 3.12, Flask 3.1, SQLite, plain HTML/CSS/JS.

## At a glance

| Question | Answer |
|---|---|
| What does it do? | An employee thanks a colleague in public; an administrator can hide, restore or delete a kudos |
| Who can read the feed? | Signed-in employees only |
| What stops abuse? | Message rules, duplicate check, rate limit, reports, and a moderation audit log |
| How big is it? | 3 Python files (~800 lines), 3 front-end files, 19 tests |
| What is missing? | Notifications, SSO, email, automated browser tests (see [Known limits](#known-limits)) |

## Quick start

Windows (PowerShell or Git Bash):

```bash
python -m venv .venv
source .venv/Scripts/activate         # Git Bash
# .venv\Scripts\activate              # PowerShell
pip install -r requirements.txt

python db.py                          # create kudos.db with demo users and 4 kudos
python app.py                         # then open http://127.0.0.1:5000
```

macOS or Linux:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python db.py && python app.py
```

If port 5000 is busy, set `PORT` first: `PORT=5001 python app.py`.

### Demo accounts

Password for all of them: `Password123!`

| Email | Role |
|---|---|
| `alice@datacom.example` | employee |
| `bob@datacom.example` | employee |
| `carol@datacom.example` | employee |
| `dave@datacom.example` | employee |
| `erin@datacom.example` | employee |
| `admin@datacom.example` | administrator |

Demo data only. Never use these accounts or this password outside a demo.

## A five-minute walk through the feature

1. Sign in as `alice@datacom.example`. The feed shows the seeded kudos, newest
   first, and the count above it.
2. Choose `Bob Patel`, write a message, and press **Send kudos**. The card
   appears at the top and the form clears.
3. Send the same text again. You get *"You already sent this message to this
   colleague in the last 24 hours."* The text stays in the box.
4. Press **Report** on any card. An administrator will now see it.
5. Sign out, sign in as `admin@datacom.example`. The **Moderation** panel lists
   hidden and reported kudos. **Hide** takes a kudos off the feed and asks for a
   reason. **Restore** puts it back. **Delete** removes it for good and keeps a
   copy of the text in the audit log.

## Tests

```bash
python -m unittest discover -s tests -v
```

19 tests, all passing. Each test builds its own temporary database, so your
`kudos.db` is never touched.

| Area | Covered by |
|---|---|
| Sign-in, sign-out, session | `test_feed_and_kudos_need_a_signed_in_user`, `test_bad_password_and_unknown_email_look_the_same`, `test_logout_ends_the_session` |
| No data leaks | `test_api_never_returns_a_password_hash_or_other_emails` |
| Creating kudos | `test_user_can_send_kudos_and_sees_it_in_the_feed`, `test_kudos_to_yourself_is_refused`, `test_unknown_recipient_is_refused` |
| Message rules | `test_message_rules` |
| Abuse control | `test_same_message_to_same_person_twice_is_refused`, `test_rate_limit_stops_a_flood`, `test_state_changing_calls_need_json` |
| Feed | `test_feed_is_paginated`, `test_page_size_is_capped` |
| Permissions | `test_employee_cannot_moderate` |
| Moderation | `test_admin_hide_..._keeps_the_reason`, `test_admin_can_restore_a_hidden_kudos`, `test_admin_delete_removes_the_kudos_but_keeps_the_audit_copy` |
| Reports | `test_report_puts_kudos_in_the_admin_queue_once`, `test_hidden_kudos_cannot_be_reported` |

## Features

- **Sign in.** Hashed passwords, signed session cookie, one message for a wrong
  password and an unknown email, so the page cannot be used to find out who has
  an account.
- **Give kudos.** Pick a colleague from a list, write 2–500 characters, send.
  Self-kudos, links, blocked words, duplicates and floods are refused with a
  plain message next to the field at fault.
- **Feed.** Newest first, 10 per request, only visible kudos, relative
  timestamps with the exact time on hover, and a "Show older kudos" button.
- **Report.** Any employee can flag a kudos once, with an optional reason. A
  report is not a downvote: the kudos stays visible until an administrator acts.
- **Moderate.** An administrator sees one queue of hidden and reported kudos and
  can hide (reversible), restore, or delete. Every action writes a row to
  `moderation_log` with the administrator, the time, the reason and a copy of
  the message, so deleting a kudos cannot delete the evidence.
- **Responsive.** Two columns above 860 px, one below. Works at 320 px.

## Project layout

```
kudos/
├── app.py               Flask app: routes, sessions, permissions, headers, logging
├── moderation.py        message rules, duplicate and rate-limit queries
├── db.py                schema, connection, demo seed
├── static/
│   ├── index.html       the whole UI, one page
│   ├── app.js           fetch calls and DOM updates
│   └── styles.css       responsive layout, no framework
├── tests/test_app.py    19 unittest cases
├── SPECIFICATION.md     requirements, design, plan, review log, test map
├── requirements.txt     Flask only
└── .gitignore           ignores kudos.db, __pycache__, .venv, .env
```

## API

All endpoints return JSON. All data endpoints need the session cookie. Every
state-changing call must send `Content-Type: application/json`.

| Method | Path | Who | Purpose |
|---|---|---|---|
| GET | `/api/me` | any | Who am I |
| POST | `/api/login`, `/api/logout` | any | Start or end a session |
| GET | `/api/users?q=` | employee | Colleague list, never yourself, names only |
| GET | `/api/kudos?page=&per_page=` | employee | Visible feed, newest first |
| POST | `/api/kudos` | employee | Create a kudos |
| POST | `/api/kudos/<id>/report` | employee | Report a kudos once |
| POST | `/api/kudos/<id>/hide`, `/restore` | admin | Hide or restore |
| DELETE | `/api/kudos/<id>?reason=` | admin | Delete for good, keep the audit row |
| GET | `/api/admin/flagged` | admin | Hidden and reported kudos |
| GET | `/healthz` | any | Liveness check |

`page` starts at 1. `per_page` defaults to 20 and is capped at 50; the UI asks
for 10.

Try it with curl, once you are signed in from a browser that shares the cookie
jar:

```bash
curl -c jar -H "Content-Type: application/json" \
     -d '{"email":"alice@datacom.example","password":"Password123!"}' \
     http://127.0.0.1:5000/api/login

curl -b jar http://127.0.0.1:5000/api/kudos?page=1\&per_page=10
```

Every failure has the same shape:

```json
{"error": {"code": "duplicate",
           "message": "You already sent this message to this colleague in the last 24 hours."}}
```

Error codes: `unauthenticated`, `forbidden`, `not_found`, `validation_error`,
`invalid_json`, `invalid_credentials`, `duplicate`, `rate_limited`,
`already_hidden`, `already_visible`, `already_reported`,
`unsupported_media_type`, `server_error`.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `SECRET_KEY` | `dev-key-change-me` | Signing key for the session cookie. **Set this.** |
| `KUDOS_DB` | `kudos.db` next to `app.py` | Database file. Put it outside the code folder in production. |
| `KUDOS_HTTPS` | unset | Set to `1` behind TLS so the session cookie is `Secure`. |
| `PORT` | `5000` | Port for `python app.py`. |

## Where the data lives

| Table | Holds |
|---|---|
| `users` | name, email, password hash, role |
| `kudos` | message, sender, recipient, time, plus `is_visible`, `moderated_by`, `moderated_at`, `reason_for_moderation` |
| `kudos_reports` | one report per user per kudos, with status `open`, `actioned` or `dismissed` |
| `moderation_log` | every hide, restore and delete, with a copy of the message. No foreign key to `kudos` on purpose |

To read the audit trail:

```bash
python - <<'PY'
from db import connect
for row in connect("kudos.db").execute(
    "SELECT created_at, action, kudos_id, admin_id, reason, message_snapshot"
    " FROM moderation_log ORDER BY id DESC LIMIT 20"):
    print(dict(row))
PY
```

To start over, delete `kudos.db` (and `kudos.db-wal`, `kudos.db-shm`) and run
`python db.py` again.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `ModuleNotFoundError: flask` | The virtual environment is not active. Activate it, then `pip install -r requirements.txt` |
| Port 5000 already in use | `PORT=5001 python app.py` |
| Feed is empty after a restart | You are looking at a different database. Check `KUDOS_DB` |
| Sign-in says the email and password do not match | Demo data was never loaded, or `kudos.db` was deleted. Run `python db.py` |
| Changes to CSS or JS do not show | Hard refresh (Ctrl+F5). Flask sends static files with a cache header |
| `unable to open database file` | The folder in `KUDOS_DB` does not exist. Create it first |

## Known limits

- The blocklist catches the obvious and nothing else. Human review is the real
  control.
- No email or chat notifications yet.
- Offset pagination. Fine at this size; switch to a cursor when the feed grows.
- `window.prompt` and `window.alert` are used for reports and moderation
  reasons. They work and they are accessible, but they look plain.
- The browser pass is manual. Automated end-to-end tests are the next step.
- One SQLite file means one application server. More than one needs PostgreSQL.

## Before this goes near production

1. Replace demo sign-in with company SSO, and delete the demo users.
2. Set a long random `SECRET_KEY` and serve over HTTPS (`KUDOS_HTTPS=1`).
3. Run behind `waitress` (Windows) or `gunicorn` (Linux), not the Flask
   development server.
4. Move `KUDOS_DB` outside the code folder and back it up on a schedule.
5. Replace the small blocklist with a reviewed list or a moderation service.
6. Decide a retention period for the audit log.

## Notes on the process

The specification came first and the code came second, which is the point of the
exercise. Three things were only caught because I read the draft as an architect
rather than a typist: the missing moderation path, moderation that could not be
undone or attributed, and deletion that would have destroyed the evidence. All
three are in §6 of `SPECIFICATION.md`.

The draft also invented points, badges and reactions. I removed them. They were
not asked for, and untested extras are how a simple feature becomes a hard one.

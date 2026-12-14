# Kudos

Public peer recognition for the internal employee portal. One page, one small
API, one SQLite file.

Built from `SPECIFICATION.md` in this repository. Read that first if you want to
know *why* the code looks the way it does.

## Quick start

```bash
python -m venv .venv
source .venv/Scripts/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python db.py                         # create kudos.db and demo users
python app.py                        # http://127.0.0.1:5000
```

Demo accounts (demo data only — never use this in production):

| Email | Role |
|---|---|
| `alice@datacom.example` | employee |
| `bob@datacom.example` | employee |
| `carol@datacom.example` | employee |
| `dave@datacom.example` | employee |
| `erin@datacom.example` | employee |
| `admin@datacom.example` | administrator |

Password for all of them: `Password123!`

## Tests

```bash
python -m unittest discover -s tests -v
```

19 tests. Each one builds a temporary database, so your own `kudos.db` is never
touched. The suite covers sign-in, every message rule, duplicates, the rate
limit, pagination, permissions, hide, restore, delete with audit, and reports.

## What it does

- **Sign in.** Session cookie, hashed passwords, no hint about which emails exist.
- **Give kudos.** Pick a colleague, write 2–500 characters, send. Self-kudos,
  links, blocked words, duplicates and floods are refused with plain messages.
- **Feed.** Newest first, 10 per page, only visible kudos, relative timestamps.
- **Report.** Any employee can flag a kudos once, with an optional reason.
- **Moderate.** An administrator can hide (reversible), restore, or delete a
  kudos, and sees one queue of hidden and reported items. Every action writes a
  row to `moderation_log`, and a deleted kudos keeps a copy of its text there.

## Project layout

```
kudos/
├── app.py               Flask app: routes, sessions, permissions, logging
├── moderation.py        message rules, duplicate and rate queries
├── db.py                schema, connection, demo seed
├── static/
│   ├── index.html       the whole UI, one page
│   ├── app.js           fetch calls and DOM updates
│   └── styles.css       responsive layout, no framework
├── tests/test_app.py    19 unittest cases
├── SPECIFICATION.md     requirements, design, plan, review log
└── requirements.txt
```

## API in one look

| Method | Path | Who |
|---|---|---|
| GET | `/api/me` | signed in |
| POST | `/api/login`, `/api/logout` | anyone |
| GET | `/api/users?q=` | signed in |
| GET | `/api/kudos?page=&per_page=` | signed in |
| POST | `/api/kudos` | signed in |
| POST | `/api/kudos/<id>/report` | signed in |
| POST | `/api/kudos/<id>/hide`, `/api/kudos/<id>/restore` | admin |
| DELETE | `/api/kudos/<id>?reason=` | admin |
| GET | `/api/admin/flagged` | admin |
| GET | `/healthz` | anyone |

Errors always look the same:

```json
{"error": {"code": "duplicate", "message": "You already sent this message to this colleague in the last 24 hours."}}
```

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `SECRET_KEY` | `dev-key-change-me` | Signing key for the session cookie. **Set this.** |
| `KUDOS_DB` | `kudos.db` next to `app.py` | Database file. Keep it out of the code folder in production. |
| `KUDOS_HTTPS` | unset | Set to `1` behind TLS so the session cookie is `Secure`. |
| `PORT` | `5000` | Port for `python app.py`. |

## Before this goes near production

1. Replace demo sign-in with company SSO, and delete the demo users.
2. Set a long random `SECRET_KEY` and serve over HTTPS.
3. Run behind `waitress` or `gunicorn`, not the Flask development server.
4. Back up `kudos.db`, or move to PostgreSQL if you need more than one app server.
5. Replace the small blocklist with a reviewed list or a moderation service.

## Known limits

- The blocklist catches the obvious and nothing else. Human review is the real
  control.
- No email or chat notifications yet.
- Offset pagination. Fine at this size; switch to a cursor when the feed grows.
- The browser pass is manual. Automated end-to-end tests are the next step.

## Notes on the process

The specification came first and the code came second, which is the point of the
exercise. Three things were only caught because I read the draft as an architect
rather than a typist: the missing moderation path, moderation that could not be
undone or attributed, and deletion that would have destroyed the evidence. All
three are in §6 of `SPECIFICATION.md`.

The draft also invented points, badges and reactions. I removed them. They were
not asked for, and untested extras are how a simple feature becomes a hard one.

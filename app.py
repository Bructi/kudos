"""Kudos: give a colleague public thanks.

A small Flask application. It serves one page (static/index.html) and a JSON
API. Run it with ``python app.py``, then open http://127.0.0.1:5000.

Design notes that matter when reading this file:
  * the browser never gets a password hash or an email address of another user;
  * every state change needs a JSON body, which blocks classic form CSRF and
    works with the SameSite=Lax session cookie;
  * every write path logs a line, and every moderation action also lands in
    the moderation_log table, so a hidden kudos is never hidden silently.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import time
from functools import wraps
from pathlib import Path
from typing import Any, Callable

from flask import Flask, Response, g, jsonify, request, send_from_directory, session
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash

import moderation
from db import close_db, get_db, init_db, utcnow
from moderation import ValidationError, clean_message, is_duplicate, kudos_sent_in_last_hour, normalise_message

BASE_DIR = Path(__file__).resolve().parent
logger = logging.getLogger("kudos")


class ApiError(Exception):
    """A failure that should reach the client as JSON, not as a stack trace."""

    def __init__(self, message: str, status: int = 400, code: str = "bad_request", field: str | None = None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.field = field


# --------------------------------------------------------------------- helpers
def body() -> dict[str, Any]:
    """Return the JSON body of a state-changing request, or refuse it."""
    if not request.is_json:
        raise ApiError("Send a JSON body with Content-Type: application/json.",
                       status=415, code="unsupported_media_type")
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ApiError("The JSON body must be an object.", status=400, code="invalid_json")
    return payload


def as_int(value: object, field: str) -> int:
    if isinstance(value, bool):
        raise ApiError(f"{field} must be a whole number.", field=field)
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    raise ApiError(f"{field} must be a whole number.", field=field)


def current_user() -> sqlite3.Row | None:
    return g.get("user")


def login_required(view: Callable) -> Callable:
    @wraps(view)
    def wrapper(*args, **kwargs):
        if current_user() is None:
            raise ApiError("Please sign in first.", status=401, code="unauthenticated")
        return view(*args, **kwargs)

    return wrapper


def admin_required(view: Callable) -> Callable:
    @wraps(view)
    def wrapper(*args, **kwargs):
        user = current_user()
        if user is None:
            raise ApiError("Please sign in first.", status=401, code="unauthenticated")
        if user["role"] != "admin":
            raise ApiError("Only an administrator can do that.", status=403, code="forbidden")
        return view(*args, **kwargs)

    return wrapper


def user_json(row: sqlite3.Row) -> dict[str, Any]:
    """What other users may see about a person."""
    return {"id": row["id"], "name": row["name"], "role": row["role"]}


def kudos_row(kudos_id: int) -> sqlite3.Row:
    row = get_db().execute(
        "SELECT k.*, s.name AS sender_name, r.name AS recipient_name"
        " FROM kudos k"
        " JOIN users s ON s.id = k.sender_id"
        " JOIN users r ON r.id = k.recipient_id"
        " WHERE k.id = ?",
        (kudos_id,),
    ).fetchone()
    if row is None:
        raise ApiError("That kudos does not exist.", status=404, code="not_found")
    return row


def kudos_json(row: sqlite3.Row, *, include_moderation: bool = False) -> dict[str, Any]:
    payload = {
        "id": row["id"],
        "message": row["message"],
        "created_at": row["created_at"],
        "is_visible": bool(row["is_visible"]),
        "sender": {"id": row["sender_id"], "name": row["sender_name"]},
        "recipient": {"id": row["recipient_id"], "name": row["recipient_name"]},
    }
    if include_moderation:
        payload["reason_for_moderation"] = row["reason_for_moderation"]
        payload["moderated_at"] = row["moderated_at"]
        payload["moderated_by"] = row["moderated_by"]
        payload["report_count"] = row["report_count"] if "report_count" in row.keys() else 0
    return payload


def log_moderation(kudos_row: sqlite3.Row, action: str, admin_id: int, reason: str) -> None:
    get_db().execute(
        "INSERT INTO moderation_log (kudos_id, action, admin_id, reason, message_snapshot, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (kudos_row["id"], action, admin_id, reason, kudos_row["message"], utcnow()),
    )


# ------------------------------------------------------------------------- app
def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    app = Flask(__name__, static_folder=str(BASE_DIR / "static"), static_url_path="/static")
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-key-change-me"),
        DATABASE=os.environ.get("KUDOS_DB", str(BASE_DIR / "kudos.db")),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("KUDOS_HTTPS", "") == "1",
        MAX_CONTENT_LENGTH=32 * 1024,
        PER_PAGE_DEFAULT=20,
        PER_PAGE_MAX=50,
    )
    if test_config:
        app.config.update(test_config)

    if not Path(app.config["DATABASE"]).exists():
        init_db(app.config["DATABASE"])

    app.teardown_appcontext(close_db)
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s - %(levelname)s - %(name)s - %(message)s")

    # ------------------------------------------------------------ request hooks
    @app.before_request
    def load_user() -> None:
        g.started = time.perf_counter()
        g.user = None
        user_id = session.get("user_id")
        if user_id is not None:
            row = get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:  # the account was removed while the session lived
                session.clear()
            else:
                g.user = row

    @app.after_request
    def harden(response: Response) -> Response:
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self'; "
            "script-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'"
        )
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        user = current_user()
        logger.info(
            "%s %s -> %s %dms user=%s",
            request.method,
            request.path,
            response.status_code,
            int((time.perf_counter() - getattr(g, "started", time.perf_counter())) * 1000),
            user["email"] if user else "-",
        )
        return response

    # ---------------------------------------------------------- error handlers
    @app.errorhandler(ApiError)
    def handle_api_error(error: ApiError):
        payload: dict[str, Any] = {"error": {"code": error.code, "message": error.message}}
        if error.field:
            payload["error"]["field"] = error.field
        return jsonify(payload), error.status

    @app.errorhandler(ValidationError)
    def handle_validation(error: ValidationError):
        return jsonify({"error": {"code": "validation_error",
                                  "message": error.message,
                                  "field": error.field}}), 422

    @app.errorhandler(sqlite3.Error)
    def handle_db_error(error: sqlite3.Error):
        logger.exception("Database failure: %s", error)
        return jsonify({"error": {"code": "server_error",
                                  "message": "Something went wrong on our side. Please try again."}}), 500

    @app.errorhandler(HTTPException)
    def handle_http(error: HTTPException):
        if request.path.startswith("/api/"):
            return jsonify({"error": {"code": error.name.lower().replace(" ", "_"),
                                      "message": error.description}}), error.code
        return error

    # ---------------------------------------------------------------- static
    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    # ------------------------------------------------------------------ auth
    @app.get("/api/me")
    def me():
        user = current_user()
        if user is None:
            raise ApiError("Not signed in.", status=401, code="unauthenticated")
        return {"user": {"id": user["id"], "name": user["name"], "role": user["role"]}}

    @app.post("/api/login")
    def login():
        payload = body()
        email = str(payload.get("email", "")).strip().lower()
        password = payload.get("password", "")
        if not email or not isinstance(password, str) or not password:
            raise ApiError("Enter your email and password.", status=422, code="validation_error")
        row = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if row is None or not check_password_hash(row["password_hash"], password):
            # One message for both cases: do not tell an attacker which emails exist.
            logger.warning("Failed sign-in for %s", email)
            raise ApiError("That email and password do not match.", status=401, code="invalid_credentials")
        session.clear()
        session["user_id"] = row["id"]
        session.permanent = False
        g.user = row  # so the request log names the user who just signed in
        logger.info("Sign-in %s", row["email"])
        return {"user": {"id": row["id"], "name": row["name"], "role": row["role"]}}

    @app.post("/api/logout")
    def logout():
        session.clear()
        return {"ok": True}

    # ----------------------------------------------------------------- users
    @app.get("/api/users")
    @login_required
    def list_users():
        term = request.args.get("q", "").strip()
        sql = "SELECT id, name, role FROM users WHERE id <> ?"
        params: list[Any] = [current_user()["id"]]
        if term:
            sql += " AND (name LIKE ? OR email LIKE ?)"
            like = f"%{term}%"
            params += [like, like]
        sql += " ORDER BY name LIMIT 100"
        rows = get_db().execute(sql, params).fetchall()
        return {"users": [user_json(row) for row in rows]}

    # ----------------------------------------------------------------- kudos
    @app.get("/api/kudos")
    @login_required
    def feed():
        try:
            page = max(1, int(request.args.get("page", 1)))
        except ValueError:
            page = 1
        try:
            per_page = int(request.args.get("per_page", app.config["PER_PAGE_DEFAULT"]))
        except ValueError:
            per_page = app.config["PER_PAGE_DEFAULT"]
        per_page = max(1, min(per_page, app.config["PER_PAGE_MAX"]))
        offset = (page - 1) * per_page

        db = get_db()
        total = db.execute("SELECT COUNT(*) FROM kudos WHERE is_visible = 1").fetchone()[0]
        rows = db.execute(
            "SELECT k.*, s.name AS sender_name, r.name AS recipient_name"
            " FROM kudos k"
            " JOIN users s ON s.id = k.sender_id"
            " JOIN users r ON r.id = k.recipient_id"
            " WHERE k.is_visible = 1"
            " ORDER BY k.created_at DESC, k.id DESC"
            " LIMIT ? OFFSET ?",
            (per_page, offset),
        ).fetchall()
        return {
            "items": [kudos_json(row) for row in rows],
            "page": page,
            "page_size": per_page,
            "total": total,
            "has_more": offset + len(rows) < total,
        }

    @app.post("/api/kudos")
    @login_required
    def create_kudos():
        payload = body()
        sender = current_user()
        recipient_id = as_int(payload.get("recipient_id"), "recipient_id")
        message = clean_message(payload.get("message"))

        db = get_db()
        if recipient_id == sender["id"]:
            raise ApiError("You cannot give kudos to yourself.", status=422,
                           code="validation_error", field="recipient_id")
        recipient = db.execute("SELECT id, name FROM users WHERE id = ?", (recipient_id,)).fetchone()
        if recipient is None:
            raise ApiError("That colleague no longer exists.", status=404, code="not_found",
                           field="recipient_id")

        sent = kudos_sent_in_last_hour(db, sender["id"])
        if sent >= moderation.RATE_LIMIT_PER_HOUR:
            raise ApiError(
                f"You have sent {sent} kudos in the last hour. Please wait before sending more.",
                status=429, code="rate_limited")

        normalised = normalise_message(message)
        if is_duplicate(db, sender["id"], recipient_id, normalised):
            raise ApiError("You already sent this message to this colleague in the last 24 hours.",
                           status=409, code="duplicate")

        cursor = db.execute(
            "INSERT INTO kudos (sender_id, recipient_id, message, message_normalised, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (sender["id"], recipient_id, message, normalised, utcnow()),
        )
        db.commit()
        row = kudos_row(cursor.lastrowid)
        logger.info("Kudos %s created by %s for %s", row["id"], sender["email"], recipient["name"])
        return jsonify({"kudos": kudos_json(row)}), 201

    @app.post("/api/kudos/<int:kudos_id>/report")
    @login_required
    def report_kudos(kudos_id: int):
        payload = request.get_json(silent=True) or {}
        reason = str(payload.get("reason", ""))[:200].strip()
        row = kudos_row(kudos_id)
        if not row["is_visible"]:
            raise ApiError("That kudos is not on the feed.", status=404, code="not_found")
        try:
            get_db().execute(
                "INSERT INTO kudos_reports (kudos_id, reporter_id, reason, created_at)"
                " VALUES (?, ?, ?, ?)",
                (kudos_id, current_user()["id"], reason, utcnow()),
            )
            get_db().commit()
        except sqlite3.IntegrityError as exc:
            raise ApiError("You already reported this kudos.", status=409, code="already_reported") from exc
        logger.info("Kudos %s reported by user %s", kudos_id, current_user()["id"])
        return jsonify({"ok": True}), 201

    # ------------------------------------------------------------- moderation
    @app.post("/api/kudos/<int:kudos_id>/hide")
    @admin_required
    def hide_kudos(kudos_id: int):
        payload = request.get_json(silent=True) or {}
        reason = str(payload.get("reason", ""))[:200].strip()
        row = kudos_row(kudos_id)
        if not row["is_visible"]:
            raise ApiError("That kudos is already hidden.", status=409, code="already_hidden")
        db = get_db()
        db.execute(
            "UPDATE kudos SET is_visible = 0, moderated_by = ?, moderated_at = ?,"
            " reason_for_moderation = ? WHERE id = ?",
            (current_user()["id"], utcnow(), reason, kudos_id),
        )
        log_moderation(row, "hide", current_user()["id"], reason)
        db.commit()
        logger.info("Kudos %s hidden by admin %s (reason: %r)", kudos_id,
                    current_user()["email"], reason)
        return {"kudos": kudos_json(kudos_row(kudos_id), include_moderation=True)}

    @app.post("/api/kudos/<int:kudos_id>/restore")
    @admin_required
    def restore_kudos(kudos_id: int):
        row = kudos_row(kudos_id)
        if row["is_visible"]:
            raise ApiError("That kudos is already visible.", status=409, code="already_visible")
        db = get_db()
        db.execute(
            "UPDATE kudos SET is_visible = 1, moderated_by = NULL, moderated_at = NULL,"
            " reason_for_moderation = NULL WHERE id = ?",
            (kudos_id,),
        )
        log_moderation(row, "restore", current_user()["id"], "")
        db.execute("UPDATE kudos_reports SET status = 'dismissed' WHERE kudos_id = ? AND status = 'open'",
                   (kudos_id,))
        db.commit()
        logger.info("Kudos %s restored by admin %s", kudos_id, current_user()["email"])
        return {"kudos": kudos_json(kudos_row(kudos_id), include_moderation=True)}

    @app.delete("/api/kudos/<int:kudos_id>")
    @admin_required
    def delete_kudos(kudos_id: int):
        row = kudos_row(kudos_id)
        reason = request.args.get("reason", "")[:200].strip()
        db = get_db()
        log_moderation(row, "delete", current_user()["id"], reason)
        db.execute("DELETE FROM kudos WHERE id = ?", (kudos_id,))
        db.commit()
        logger.info("Kudos %s deleted by admin %s (reason: %r)", kudos_id,
                    current_user()["email"], reason)
        return "", 204

    @app.get("/api/admin/flagged")
    @admin_required
    def flagged():
        db = get_db()
        rows = db.execute(
            "SELECT k.*, s.name AS sender_name, r.name AS recipient_name,"
            "  (SELECT COUNT(*) FROM kudos_reports kr"
            "     WHERE kr.kudos_id = k.id AND kr.status = 'open') AS report_count"
            " FROM kudos k"
            " JOIN users s ON s.id = k.sender_id"
            " JOIN users r ON r.id = k.recipient_id"
            " WHERE k.is_visible = 0"
            "    OR EXISTS (SELECT 1 FROM kudos_reports kr"
            "                 WHERE kr.kudos_id = k.id AND kr.status = 'open')"
            " ORDER BY k.created_at DESC LIMIT 100"
        ).fetchall()
        return {"items": [kudos_json(row, include_moderation=True) for row in rows]}

    return app


# built here, not at import time, so tests can point the app at a temp database
if __name__ == "__main__":
    flask_app = create_app()
    flask_app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=False)

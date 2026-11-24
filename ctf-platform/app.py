import csv
import gzip
import hashlib
import hmac
import io
import os
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from functools import wraps
from urllib.parse import urlparse

from flask import (Flask, Response, abort, flash, g, jsonify, make_response,
                   redirect, render_template, request, send_from_directory,
                   session, url_for)
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import and_, event, func, inspect as sa_inspect, or_, text
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
UPLOAD_DIR = os.path.join(BASE_DIR, "static", "uploads")
CHALLENGE_UPLOAD_DIR = os.path.join(UPLOAD_DIR, "challenges")
os.makedirs(INSTANCE_DIR, exist_ok=True)
os.makedirs(CHALLENGE_UPLOAD_DIR, exist_ok=True)

MAX_BG_BYTES = 6 * 1024 * 1024
MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024
MAX_TEAM_SIZE = 3
TEAM_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{2,39}$")


def load_secret_key():
    env = os.environ.get("SECRET_KEY")
    if env:
        return env
    path = os.path.join(INSTANCE_DIR, "secret.key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
        os.chmod(path, 0o600)
    with open(path) as f:
        return f.read().strip()


app = Flask(__name__)
app.config.update(
    SECRET_KEY=load_secret_key(),
    SQLALCHEMY_DATABASE_URI="sqlite:///" + os.path.join(INSTANCE_DIR, "ctf.db"),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    TEMPLATES_AUTO_RELOAD=False,
    SEND_FILE_MAX_AGE_DEFAULT=31536000,
    MAX_CONTENT_LENGTH=32 * 1024 * 1024,  # 32 MB (forms + uploads)
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("HTTPS") == "1",
)
db = SQLAlchemy(app)

with app.app_context():
    @event.listens_for(db.engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        if app.config.get("SQLALCHEMY_DATABASE_URI", "").startswith("sqlite"):
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
                cursor.execute("PRAGMA busy_timeout=10000")
                cursor.execute("PRAGMA cache_size=-64000")
                cursor.execute("PRAGMA mmap_size=268435456")
                cursor.execute("PRAGMA temp_store=MEMORY")
            except Exception:
                pass
            finally:
                cursor.close()


_GZIP_STATIC_CACHE = {}


@app.after_request
def compress_response(response):
    accept_encoding = request.headers.get("Accept-Encoding", "")
    if "gzip" not in accept_encoding.lower():
        return response
    if response.status_code < 200 or response.status_code >= 300:
        return response

    content_type = (response.headers.get("Content-Type") or "").lower()
    if "text/event-stream" in content_type:
        return response

    compressible_types = (
        "text/",
        "application/json",
        "application/javascript",
        "image/svg+xml",
    )
    if not any(ct in content_type for ct in compressible_types):
        return response

    if response.headers.get("Content-Encoding"):
        return response

    if request.path.startswith("/static/"):
        cached = _GZIP_STATIC_CACHE.get(request.path)
        if cached is not None:
            response.set_data(cached)
            response.headers["Content-Encoding"] = "gzip"
            response.headers["Content-Length"] = str(len(cached))
            vary = response.headers.get("Vary")
            if not vary:
                response.headers["Vary"] = "Accept-Encoding"
            elif "accept-encoding" not in vary.lower():
                response.headers["Vary"] = f"{vary}, Accept-Encoding"
            return response

    if response.direct_passthrough:
        response.direct_passthrough = False

    try:
        data = response.get_data()
    except Exception:
        return response

    if len(data) < 500:
        return response

    compressed_data = gzip.compress(data, compresslevel=6)
    if request.path.startswith("/static/"):
        _GZIP_STATIC_CACHE[request.path] = compressed_data

    response.set_data(compressed_data)
    response.headers["Content-Encoding"] = "gzip"
    response.headers["Content-Length"] = str(len(compressed_data))
    vary = response.headers.get("Vary")
    if not vary:
        response.headers["Vary"] = "Accept-Encoding"
    elif "accept-encoding" not in vary.lower():
        response.headers["Vary"] = f"{vary}, Accept-Encoding"
    return response


# --------------------------------------------------------------------------
# Models
# --------------------------------------------------------------------------
def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Team(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(40), unique=True, nullable=False)
    invite_code = db.Column(db.String(16), unique=True, nullable=False, index=True)
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created = db.Column(db.DateTime, default=now)
    captain = db.relationship("User", foreign_keys=[created_by])
    members = db.relationship("User", back_populates="team", foreign_keys="User.team_id")

    @property
    def member_count(self):
        return len(self.members)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(24), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    team_id = db.Column(db.Integer, db.ForeignKey("team.id"), nullable=True)
    created = db.Column(db.DateTime, default=now)
    team = db.relationship("Team", foreign_keys=[team_id], back_populates="members")


class Snap(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, unique=True)
    team_id = db.Column(db.Integer, db.ForeignKey("team.id"), nullable=True)
    created = db.Column(db.DateTime, default=now)
    user = db.relationship("User", backref=db.backref("snap", uselist=False))


class Challenge(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(40), nullable=False, default="General")
    description = db.Column(db.Text, nullable=False, default="")
    hints = db.Column(db.Text)                 # one hint per line
    points = db.Column(db.Integer, nullable=False, default=100)
    flag = db.Column(db.String(255), nullable=False)
    url = db.Column(db.String(500))
    file_name = db.Column(db.String(255))      # randomised name on disk
    file_original = db.Column(db.String(160))  # name shown to players
    file_size = db.Column(db.Integer)
    visible = db.Column(db.Boolean, default=True, nullable=False)
    start_at = db.Column(db.DateTime)          # UTC; empty = always open
    end_at = db.Column(db.DateTime)            # UTC; empty = no deadline
    created = db.Column(db.DateTime, default=now)

    @property
    def hint_list(self):
        """Hints split into clean lines for templates and the player dialog."""
        return [line.strip() for line in (self.hints or "").splitlines() if line.strip()]

    def state_at(self, at=None):
        """Return live, scheduled or ended for the given UTC time."""
        at = at or now()
        if self.start_at and self.start_at > at:
            return "scheduled"
        if self.end_at and self.end_at <= at:
            return "ended"
        return "live"

    @property
    def state(self):
        return self.state_at()


class Solve(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    challenge_id = db.Column(db.Integer, db.ForeignKey("challenge.id"), nullable=False)
    solved_at = db.Column(db.DateTime, default=now)
    user = db.relationship("User")
    challenge = db.relationship("Challenge")
    __table_args__ = (db.UniqueConstraint("user_id", "challenge_id"),)


class Submission(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    challenge_id = db.Column(db.Integer, db.ForeignKey("challenge.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    team_id = db.Column(db.Integer, db.ForeignKey("team.id"), nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)
    provided_flag = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(20), nullable=False)  # 'correct', 'wrong', 'already_solved'
    created = db.Column(db.DateTime, default=now, index=True)

    user = db.relationship("User")
    challenge = db.relationship("Challenge")
    team = db.relationship("Team")


class Sacrifice(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    team_id = db.Column(db.Integer, db.ForeignKey("team.id"), nullable=True)
    sacrificed_stone = db.Column(db.String(20), nullable=False, default="mind")
    active = db.Column(db.Boolean, default=True, nullable=False)
    restored = db.Column(db.Boolean, default=False, nullable=False)
    created = db.Column(db.DateTime, default=now)
    restored_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship("User")
    team = db.relationship("Team")


class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    message = db.Column(db.Text, nullable=False, default="")
    active = db.Column(db.Boolean, default=True, nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created = db.Column(db.DateTime, default=now)
    author = db.relationship("User", foreign_keys=[created_by])


class NotificationRead(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    notification_id = db.Column(db.Integer, db.ForeignKey("notification.id"), nullable=False)
    read_at = db.Column(db.DateTime, default=now)
    __table_args__ = (db.UniqueConstraint("user_id", "notification_id"),)


class Setting(db.Model):
    key = db.Column(db.String(50), primary_key=True)
    value = db.Column(db.Text, nullable=False, default="")


THEMES = {
    "marvel": "Marvel Cinematic (Stark Red & Gold)",
    "arena": "Hulk (Cosmic Green)",
    "ember": "Iron Man (Crimson Ember)",
    "frost": "Captain America (Tactical Blue)",
    "violet": "Thor (Storm Purple)",
}

# The six Infinity Stones double as the six challenge categories. Clearing
# every challenge inside a stone's category earns that stone; all six unlock
# the Snap.
STONES = [
    {"key": "space",   "cat": "Space Stone",   "name": "Space",   "color": "#3b82f6", "rgb": "59, 130, 246"},
    {"key": "power",   "cat": "Power Stone",   "name": "Power",   "color": "#a855f7", "rgb": "168, 85, 247"},
    {"key": "reality", "cat": "Reality Stone", "name": "Reality", "color": "#ef4444", "rgb": "239, 68, 68"},
    {"key": "mind",    "cat": "Mind Stone",    "name": "Mind",    "color": "#eab308", "rgb": "234, 179, 8"},
    {"key": "soul",    "cat": "Soul Stone",    "name": "Soul",    "color": "#f97316", "rgb": "249, 115, 22"},
    {"key": "time",    "cat": "Time Stone",    "name": "Time",    "color": "#22c55e", "rgb": "34, 197, 94"},
]
STONE_CATS = [s["cat"] for s in STONES]
STONE_BY_CAT = {s["cat"]: s for s in STONES}
STONE_POSITIONS = {
    "space": "Sector 01 · Middle Finger",
    "power": "Sector 02 · Index Finger",
    "reality": "Sector 03 · Ring Finger",
    "mind": "Sector 04 · Dorsal Core",
    "soul": "Sector 05 · Pinky Finger",
    "time": "Sector 06 · Thumb",
}
# A stone is claimed after this many solves in its category. Extra challenges
# beyond this count are optional — useful when an admin adds more targets.
STONE_SOLVES_REQUIRED = 3

def get_stone_solves_required():
    try:
        val = get_setting("stone_solves_required") or get_setting("stone_required")
        return max(1, int(val)) if val else STONE_SOLVES_REQUIRED
    except (ValueError, TypeError, KeyError):
        return STONE_SOLVES_REQUIRED


def get_stone_required(stone_key):
    """Return the required challenge solves to unlock a specific stone."""
    if not stone_key:
        return get_stone_solves_required()
    k = str(stone_key).lower().strip()
    key = f"stone_{k}_required"
    try:
        val = get_setting(key)
        if val is not None and str(val).strip() != "":
            return max(1, int(val))
    except (ValueError, TypeError, KeyError):
        pass
    if k == "soul":
        return 1
    return get_stone_solves_required()

DEFAULTS = {
    "platform_name": "LOST HALF",
    "tagline": "Half of everything is gone. Take it back.",
    "registration_open": "1",
    "bg_image": "",  # empty = bundled banner
    "scoreboard_visible": "1",
    "accent_theme": "arena",
    "platform_mode": "user",  # user = individual scores, team = team scores
    "stone_solves_required": "3",
    "stone_power_required": "3",
    "stone_space_required": "3",
    "stone_reality_required": "3",
    "stone_soul_required": "1",
    "stone_mind_required": "3",
    "stone_time_required": "3",
    "event_frozen": "0",  # organizer leaderboard freeze
    "event_freeze_time": "",
    "demo_challenges_seeded": "0",
    "event_start": "2026-11-15T09:00:00Z",
    "event_end": "2026-11-15T21:00:00Z",
    "soul_sacrificed_stone": "mind",
    "soul_ova_url": "",
    "soul_ova_filename": "Vormir_RedSkull_Ransomware.ova",
    "soul_ova_filesize": "1.8 GB",
    "soul_ova_sha256": "4b92c4819d9c22883ef4b14d5e2190bb466395ecb548bdf12903ff692482315a",
    "soul_vm_user": "operator",
    "soul_vm_pass": "V0rm1r_R4ns0m_2026!",
    "soul_vm_scenario": "Infected workstation with active ransomware. The victim filesystem is encrypted. Reverse the ransomware decryptor or analyze memory dumps to recover the master flag.",
    "sector_power_state": "live",
    "sector_power_release": "",
    "sector_space_state": "live",
    "sector_space_release": "",
    "sector_reality_state": "live",
    "sector_reality_release": "",
    "sector_soul_state": "live",
    "sector_soul_release": "",
    "sector_mind_state": "live",
    "sector_mind_release": "",
    "sector_time_state": "live",
    "sector_time_release": "",
}


_SETTINGS_CACHE = {}
_SETTINGS_CACHE_LOCK = threading.Lock()


def get_setting(key, default=None):
    with _SETTINGS_CACHE_LOCK:
        if key in _SETTINGS_CACHE:
            return _SETTINGS_CACHE[key]
    row = db.session.get(Setting, key)
    val = row.value if row else DEFAULTS.get(key, default)
    with _SETTINGS_CACHE_LOCK:
        _SETTINGS_CACHE[key] = val
    return val


def set_setting(key, value):
    row = db.session.get(Setting, key)
    if row:
        row.value = value
    else:
        db.session.add(Setting(key=key, value=value))
    with _SETTINGS_CACHE_LOCK:
        _SETTINGS_CACHE[key] = value


def invalidate_settings_cache():
    with _SETTINGS_CACHE_LOCK:
        _SETTINGS_CACHE.clear()


def get_theme():
    theme = get_setting("accent_theme")
    return theme if theme in THEMES else "arena"


def platform_mode():
    mode = get_setting("platform_mode")
    return mode if mode in ("user", "team") else "user"


def is_team_mode():
    return platform_mode() == "team"


def new_invite_code():
    while True:
        code = secrets.token_hex(4)
        if not Team.query.filter_by(invite_code=code).first():
            return code


def parse_datetime_field(value):
    """Parse a datetime-local form value. Blank means no schedule bound."""
    value = (value or "").strip()
    if not value:
        return None
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def challenge_started_clause(at=None):
    at = at or now()
    return or_(Challenge.start_at.is_(None), Challenge.start_at <= at)


def challenge_live_clause(at=None):
    at = at or now()
    return and_(
        challenge_started_clause(at),
        or_(Challenge.end_at.is_(None), Challenge.end_at > at),
    )


def team_solved_ids(team):
    """Challenge ids already captured by a team (admins do not count)."""
    if not team:
        return set()
    rows = (db.session.query(Solve.challenge_id)
            .join(User, User.id == Solve.user_id)
            .filter(User.team_id == team.id, User.is_admin.is_(False))
            .distinct().all())
    return {row[0] for row in rows}


def team_score(team):
    """Sum each team challenge once, regardless of how many members solved it."""
    if not team:
        return 0
    solved = (db.session.query(Solve.challenge_id, Challenge.points)
              .join(User, User.id == Solve.user_id)
              .join(Challenge, Challenge.id == Solve.challenge_id)
              .filter(User.team_id == team.id, User.is_admin.is_(False))
              .group_by(Solve.challenge_id, Challenge.points)
              .subquery())
    return int(db.session.query(func.coalesce(func.sum(solved.c.points), 0)).scalar() or 0)


def remove_user_from_team(user):
    """Remove one member, transferring captaincy or deleting an empty team."""
    team = user.team
    if not team:
        return None
    if team.created_by == user.id:
        replacement = (User.query
                       .filter(User.team_id == team.id, User.id != user.id)
                       .order_by(User.created, User.id).first())
        team.created_by = replacement.id if replacement else None
    user.team_id = None
    db.session.flush()
    if not User.query.filter_by(team_id=team.id).count():
        Snap.query.filter_by(team_id=team.id).update({Snap.team_id: None})
        Sacrifice.query.filter_by(team_id=team.id).update({Sacrifice.team_id: None})
        Submission.query.filter_by(team_id=team.id).update({Submission.team_id: None})
        db.session.delete(team)
    return team


def disband_team(team):
    User.query.filter_by(team_id=team.id).update({User.team_id: None})
    Snap.query.filter_by(team_id=team.id).update({Snap.team_id: None})
    Sacrifice.query.filter_by(team_id=team.id).update({Sacrifice.team_id: None})
    Submission.query.filter_by(team_id=team.id).update({Submission.team_id: None})
    db.session.delete(team)


# --------------------------------------------------------------------------
# Helpers: rate limiting, CSRF, auth decorators
# --------------------------------------------------------------------------
_hits = defaultdict(deque)
_hits_lock = threading.Lock()


def allow_rate_limit(key, limit, window):
    """Thread-safe sliding-window rate limiter with automatic stale-key cleanup."""
    t = time.time()
    with _hits_lock:
        q = _hits[key]
        while q and t - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            oldest = q[0]
            retry_after = max(1, int(window - (t - oldest)))
            return False, retry_after
        q.append(t)
        # Periodically prune stale keys when dictionary grows
        if len(_hits) > 2000:
            stale = [k for k, v in list(_hits.items()) if not v or t - v[-1] > 300]
            for k in stale:
                del _hits[k]
        return True, 0


def allow(key, limit, window):
    allowed, _ = allow_rate_limit(key, limit, window)
    return allowed


def check_rate_limit(key, limit, window):
    """Check whether a rate-limit threshold is currently exceeded without consuming an attempt."""
    t = time.time()
    with _hits_lock:
        q = _hits.get(key)
        if not q:
            return True, 0
        while q and t - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            oldest = q[0]
            retry_after = max(1, int(window - (t - oldest)))
            return False, retry_after
        return True, 0


def record_rate_limit_hit(key):
    """Record an authentication failure or request timestamp for rate limiting."""
    t = time.time()
    with _hits_lock:
        _hits[key].append(t)


def reset_rate_limit(key):
    """Reset the failure counter for a key upon successful authentication."""
    with _hits_lock:
        _hits.pop(key, None)


def get_client_ip():
    """Retrieve client IP address, safely checking X-Forwarded-For if reverse-proxied."""
    xff = request.headers.get("X-Forwarded-For")
    if xff:
        return xff.split(",")[0].strip()
    return request.remote_addr or "127.0.0.1"


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not g.user:
            flash("Log in to enter the arena.", "error")
            target = request.full_path.rstrip("?") if request.query_string else request.path
            return redirect(url_for("login", next=target))
        return fn(*a, **kw)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not g.user:
            return redirect(url_for("login"))
        if not g.user.is_admin:
            abort(403)
        return fn(*a, **kw)
    return wrapper


@app.before_request
def load_user():
    uid = session.get("uid")
    g.user = db.session.get(User, uid) if uid else None
    if request.method == "POST":
        sent = request.form.get("csrf_token") or request.headers.get("X-CSRFToken") or ""
        if not sent and request.is_json:
            sent = (request.get_json(silent=True) or {}).get("csrf_token", "")
        stored = session.get("csrf", "")
        if not sent or not stored or not hmac.compare_digest(sent.encode(), stored.encode()):
            abort(400, "Your session expired. Reload the page and try again.")


@app.after_request
def security_headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; font-src 'self' https://fonts.gstatic.com data:; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "img-src 'self' data:; script-src 'self'; frame-ancestors 'none'"
    )
    if request.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "public, max-age=86400, stale-while-revalidate=604800"
    else:
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
    return resp


def get_user_sacrifice(user):
    """Return the active Sacrifice record for a user or their team."""
    if not user:
        return None
    if is_team_mode() and user.team_id:
        return Sacrifice.query.filter_by(team_id=user.team_id, active=True, restored=False).first()
    return Sacrifice.query.filter_by(user_id=user.id, active=True, restored=False).first()


def get_sacrifice_history(user):
    """Return the most recent Sacrifice record for a user or their team (even if restored)."""
    if not user:
        return None
    if is_team_mode() and user.team_id:
        return Sacrifice.query.filter_by(team_id=user.team_id).order_by(Sacrifice.id.desc()).first()
    return Sacrifice.query.filter_by(user_id=user.id).order_by(Sacrifice.id.desc()).first()


def get_designated_sacrificial_stone(user):
    """Return the stone key chosen for sacrifice for this player/team.
    If already sacrificed (active or restored), returns that stone.
    Otherwise deterministically chooses an unlocked foundational stone based on
    user/team ID, without writing to the database on GET/read requests.
    """
    if not user:
        return "power"

    query = Sacrifice.query
    if is_team_mode() and user.team_id:
        sac = query.filter_by(team_id=user.team_id).order_by(Sacrifice.id.desc()).first()
    else:
        sac = query.filter_by(user_id=user.id).order_by(Sacrifice.id.desc()).first()

    if sac:
        return sac.sacrificed_stone

    # Check which foundational stones (power, space, reality, mind) the user has unlocked
    unlocked = [s["key"] for s in stone_progress(user, check_sacrifice=False) if s["unlocked"] and s["key"] in {"power", "space", "reality", "mind"}]
    if not unlocked:
        return "power"

    seed_id = f"team_{user.team_id}" if is_team_mode() and user.team_id else f"user_{user.id}"
    idx = int(hashlib.sha256(f"{seed_id}_vormir_stone".encode("utf-8")).hexdigest(), 16) % len(unlocked)
    return unlocked[idx]


def get_sector_state(stone_key):
    """Return ('live'|'scheduled'|'locked', release_datetime_or_None) for a sector."""
    state = get_setting("sector_%s_state" % stone_key) or "live"
    release_str = get_setting("sector_%s_release" % stone_key) or ""
    release_dt = None
    if release_str:
        try:
            from datetime import datetime, timezone
            cleaned = release_str.replace("Z", "+00:00") if release_str.endswith("Z") else release_str
            dt = datetime.fromisoformat(cleaned)
            if dt.tzinfo:
                dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
            release_dt = dt
        except Exception:
            pass

    # Auto-promote to live if scheduled date has arrived
    if state == "scheduled" and release_dt:
        try:
            if release_dt <= now():
                state = "live"
        except Exception:
            pass

    return state, release_dt


def has_sacrificial_stone(user):
    """Check if the user/team has collected at least 1 foundational stone (Power, Space, Reality, or Mind)."""
    if not user:
        return False
    stones = stone_progress(user, check_sacrifice=False)
    unlocked_keys = {s["key"] for s in stones if s["unlocked"] and s["key"] in {"power", "space", "reality", "mind"}}
    return len(unlocked_keys) >= 1


def has_cornerstone_stones(user):
    """Alias for template and logic compatibility: minimum 1 foundational stone requirement."""
    return has_sacrificial_stone(user)


def stone_progress(user, check_sacrifice=True):
    """Per-stone completion for one player or their team. Returns six dicts."""
    totals = dict(db.session.query(Challenge.category, func.count(Challenge.id))
                  .filter(Challenge.visible.is_(True),
                          Challenge.category.in_(STONE_CATS),
                          challenge_started_clause())
                  .group_by(Challenge.category).all())
    done = {}
    if user and is_team_mode() and user.team_id:
        rows = (db.session.query(Challenge.category,
                                 func.count(func.distinct(Solve.challenge_id)))
                .join(Solve, Solve.challenge_id == Challenge.id)
                .join(User, User.id == Solve.user_id)
                .filter(User.team_id == user.team_id,
                        User.is_admin.is_(False),
                        Challenge.visible.is_(True),
                        Challenge.category.in_(STONE_CATS),
                        challenge_started_clause())
                .group_by(Challenge.category).all())
        done = dict(rows)
    elif user:
        rows = (db.session.query(Challenge.category,
                                 func.count(func.distinct(Solve.challenge_id)))
                .join(Solve, Solve.challenge_id == Challenge.id)
                .filter(Solve.user_id == user.id,
                        Challenge.visible.is_(True),
                        Challenge.category.in_(STONE_CATS),
                        challenge_started_clause())
                .group_by(Challenge.category).all())
        done = dict(rows)
    out = []
    active_sac = get_user_sacrifice(user) if (user and check_sacrifice) else None

    for stone in STONES:
        total = int(totals.get(stone["cat"], 0))
        solved = min(int(done.get(stone["cat"], 0)), total)
        req_target = get_stone_required(stone["key"])
        required = min(req_target, total)
        is_unlocked = bool(required) and solved >= required
        is_sacrificed = False
        if active_sac and stone["key"] == active_sac.sacrificed_stone and is_unlocked:
            is_unlocked = False
            is_sacrificed = True
        out.append(dict(stone, total=total, solved=solved, required=required,
                        unlocked=is_unlocked, is_sacrificed=is_sacrificed))
    return out


def stone_payload(user):
    """JSON-friendly snapshot of the Stone Hunt for the flag-submission reply."""
    stones = stone_progress(user)
    collected = sum(1 for s in stones if s["unlocked"])
    active_sac = get_user_sacrifice(user)
    return dict(stones=stones, stones_collected=collected,
                stones_complete=collected == len(STONES),
                has_active_sacrifice=bool(active_sac),
                sacrificed_stone=(active_sac.sacrificed_stone if active_sac else None))


try:
    _STATIC_VERSION = int(max(
        os.path.getmtime(os.path.join(BASE_DIR, "static", "style.css")),
        os.path.getmtime(os.path.join(BASE_DIR, "static", "app.js")),
    ))
except OSError:
    _STATIC_VERSION = int(time.time())


@app.context_processor
def inject_globals():
    bg = get_setting("bg_image")
    bg_url = url_for("static", filename=("uploads/" + bg) if bg else "img/banner.png")
    static_version = _STATIC_VERSION
    stones = stone_progress(g.get("user"))
    collected = sum(1 for s in stones if s["unlocked"])
    active_sacrifice = get_user_sacrifice(g.get("user"))
    has_cornerstones = has_sacrificial_stone(g.get("user"))
    sacrifice_history = get_sacrifice_history(g.get("user"))
    soul_unlocked = any(s["key"] == "soul" and s["unlocked"] for s in stones)
    designated_stone = get_designated_sacrificial_stone(g.get("user")) if (g.get("user") and has_cornerstones) else "power"
    sacrificed_stone_key = active_sacrifice.sacrificed_stone if active_sacrifice else (sacrifice_history.sacrificed_stone if sacrifice_history else designated_stone)
    sacrificed_stone_info = next((s for s in STONES if s["key"] == sacrificed_stone_key), STONES[0])

    sector_states = {}
    for s in STONES:
        sec_state, sec_dt = get_sector_state(s["key"])
        sector_states[s["key"]] = {
            "state": sec_state,
            "release": sec_dt,
            "release_str": sec_dt.strftime("%d %b %H:%M UTC") if sec_dt else ""
        }

    unread_notifications = 0
    if g.get("user"):
        unread_notifications = (db.session.query(func.count(Notification.id))
                                .outerjoin(NotificationRead, and_(
                                    NotificationRead.notification_id == Notification.id,
                                    NotificationRead.user_id == g.user.id))
                                .filter(Notification.active.is_(True),
                                        NotificationRead.id.is_(None))
                                .scalar() or 0)
    return dict(
        csrf_token=csrf_token,
        platform_name=get_setting("platform_name"),
        tagline=get_setting("tagline"),
        registration_open=get_setting("registration_open") == "1",
        scoreboard_visible=get_setting("scoreboard_visible") == "1",
        accent_theme=get_theme(),
        platform_mode=platform_mode(),
        team_mode=is_team_mode(),
        bg_url=bg_url,
        static_version=static_version,
        me=g.get("user"),
        my_team=(g.user.team if g.get("user") else None),
        unread_notifications=unread_notifications,
        max_team_size=MAX_TEAM_SIZE,
        stones=stones,
        stones_by_cat={s["cat"]: s for s in stones},
        stones_collected=collected,
        stones_complete=collected == len(STONES),
        stone_required=get_stone_solves_required(),
        stone_requirements={s["key"]: get_stone_required(s["key"]) for s in STONES},
        active_sacrifice=active_sacrifice,
        has_cornerstones=has_cornerstones,
        sacrifice_history=sacrifice_history,
        soul_unlocked=soul_unlocked,
        designated_stone=designated_stone,
        sacrificed_stone=sacrificed_stone_key,
        sacrificed_stone_info=sacrificed_stone_info,
        stone_positions=STONE_POSITIONS,
        sector_states=sector_states,
        soul_ova_url=get_setting("soul_ova_url"),
        soul_ova_filename=get_setting("soul_ova_filename"),
        soul_ova_filesize=get_setting("soul_ova_filesize"),
        soul_ova_sha256=get_setting("soul_ova_sha256"),
        soul_vm_user=get_setting("soul_vm_user"),
        soul_vm_pass=get_setting("soul_vm_pass"),
        soul_vm_scenario=get_setting("soul_vm_scenario"),
        user_snapped=bool(g.get("user") and getattr(g.user, "snap", None)),
        event_frozen=get_setting("event_frozen") == "1",
        event_start=get_setting("event_start"),
        event_end=get_setting("event_end"),
    )


# --------------------------------------------------------------------------
# Public + user routes
# --------------------------------------------------------------------------
USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{3,24}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DUMMY_HASH = generate_password_hash("not-a-real-password")


_leaderboard_cache = {"ts": 0, "rows": []}
_frozen_leaderboard_cache = {"ts": 0, "rows": []}
_live_stats_cache = {}


def invalidate_leaderboard_cache():
    global _leaderboard_cache, _frozen_leaderboard_cache, _live_stats_cache
    _leaderboard_cache = {"ts": 0, "rows": []}
    _frozen_leaderboard_cache = {"ts": 0, "rows": []}
    _live_stats_cache.clear()


def _compute_leaderboard_rows(freeze_dt=None):
    stone_req = get_stone_solves_required()

    if is_team_mode():
        solved_q = (db.session.query(
                      User.team_id.label("team_id"),
                      Solve.challenge_id.label("challenge_id"),
                      func.min(Solve.solved_at).label("first_solve"),
                      Challenge.points.label("points"))
                  .join(Solve, Solve.user_id == User.id)
                  .join(Challenge, Challenge.id == Solve.challenge_id)
                  .filter(User.team_id.isnot(None), User.is_admin.is_(False)))
        if freeze_dt:
            solved_q = solved_q.filter(Solve.solved_at <= freeze_dt)
        solved = solved_q.group_by(User.team_id, Solve.challenge_id, Challenge.points).subquery()

        rows = (db.session.query(Team.id, Team.name,
                                 func.coalesce(func.sum(solved.c.points), 0),
                                 func.count(solved.c.challenge_id),
                                 func.max(solved.c.first_solve))
                .outerjoin(solved, solved.c.team_id == Team.id)
                .group_by(Team.id).all())
        rows.sort(key=lambda r: (-int(r[2] or 0), r[4] or datetime.max, r[1].lower()))

        cat_counts_q = (db.session.query(User.team_id, Challenge.category, func.count(func.distinct(Solve.challenge_id)))
                        .join(Solve, Solve.challenge_id == Challenge.id)
                        .join(User, User.id == Solve.user_id)
                        .filter(User.team_id.isnot(None), User.is_admin.is_(False), Challenge.visible.is_(True)))
        if freeze_dt:
            cat_counts_q = cat_counts_q.filter(Solve.solved_at <= freeze_dt)
        cat_counts = cat_counts_q.group_by(User.team_id, Challenge.category).all()
        team_stones = defaultdict(dict)
        for tid, cat, cnt in cat_counts:
            s_info = STONE_BY_CAT.get(cat)
            if s_info:
                req = get_stone_required(s_info["key"])
                team_stones[tid][s_info["key"]] = (cnt >= req)

        snapped_teams = {s.team_id for s in Snap.query.filter(Snap.team_id.isnot(None)).all()}

        return [dict(id=r[0], name=r[1], score=int(r[2] or 0),
                     solves=int(r[3] or 0), last=r[4],
                     stones=team_stones.get(r[0], {}),
                     snapped=bool(r[0] in snapped_teams)) for r in rows]

    if freeze_dt:
        solve_join_cond = and_(Solve.user_id == User.id, Solve.solved_at <= freeze_dt)
    else:
        solve_join_cond = (Solve.user_id == User.id)

    rows = (db.session.query(User.id, User.username,
                             func.coalesce(func.sum(Challenge.points), 0),
                             func.count(Solve.id), func.max(Solve.solved_at))
            .outerjoin(Solve, solve_join_cond)
            .outerjoin(Challenge, Challenge.id == Solve.challenge_id)
            .filter(User.is_admin.is_(False))
            .group_by(User.id).all())
    rows.sort(key=lambda r: (-int(r[2] or 0), r[4] or datetime.max))

    cat_counts_q = (db.session.query(User.id, Challenge.category, func.count(Solve.id))
                    .join(Solve, Solve.challenge_id == Challenge.id)
                    .join(User, User.id == Solve.user_id)
                    .filter(User.is_admin.is_(False), Challenge.visible.is_(True)))
    if freeze_dt:
        cat_counts_q = cat_counts_q.filter(Solve.solved_at <= freeze_dt)
    cat_counts = cat_counts_q.group_by(User.id, Challenge.category).all()
    user_stones = defaultdict(dict)
    for uid, cat, cnt in cat_counts:
        s_info = STONE_BY_CAT.get(cat)
        if s_info:
            req = get_stone_required(s_info["key"])
            user_stones[uid][s_info["key"]] = (cnt >= req)

    snapped_users = {s.user_id for s in Snap.query.filter(Snap.user_id.isnot(None)).all()}

    return [dict(id=r[0], name=r[1], score=int(r[2] or 0), solves=int(r[3] or 0),
                 last=r[4], stones=user_stones.get(r[0], {}),
                 snapped=bool(r[0] in snapped_users)) for r in rows]


def leaderboard_rows(user=None):
    """Scoreboard rows as dicts, cached for 6s to withstand 100+ concurrent requests."""
    global _leaderboard_cache, _frozen_leaderboard_cache
    now_ts = time.time()
    is_frozen = (get_setting("event_frozen") == "1")
    is_admin = bool(user and getattr(user, "is_admin", False))

    if is_frozen and not is_admin:
        if now_ts - _frozen_leaderboard_cache["ts"] < 6 and _frozen_leaderboard_cache["rows"]:
            rows = _frozen_leaderboard_cache["rows"]
        else:
            freeze_str = get_setting("event_freeze_time")
            freeze_dt = None
            if freeze_str:
                try:
                    cleaned = freeze_str.replace("Z", "+00:00") if freeze_str.endswith("Z") else freeze_str
                    dt = datetime.fromisoformat(cleaned)
                    if dt.tzinfo:
                        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
                    freeze_dt = dt
                except Exception:
                    pass
            rows = _compute_leaderboard_rows(freeze_dt=freeze_dt)
            _frozen_leaderboard_cache = {"ts": now_ts, "rows": rows}
    else:
        if now_ts - _leaderboard_cache["ts"] < 6 and _leaderboard_cache["rows"]:
            rows = _leaderboard_cache["rows"]
        else:
            rows = _compute_leaderboard_rows()
            _leaderboard_cache = {"ts": now_ts, "rows": rows}

    my_id = (user.team_id if is_team_mode() else user.id) if user else None
    return [dict(r, is_me=bool(my_id and r["id"] == my_id)) for r in rows]


@app.post("/api/snap")
@login_required
def api_snap():
    if not (g.user.is_admin or all(stone["unlocked"] for stone in stone_progress(g.user))):
        return jsonify(status="error",
                       message="All six stones must be mounted to trigger the Snap."), 400
    snap = Snap.query.filter_by(user_id=g.user.id).first()
    if snap is None:
        snap = Snap(user_id=g.user.id, team_id=g.user.team_id)
        db.session.add(snap)
        try:
            db.session.commit()
            invalidate_leaderboard_cache()
        except IntegrityError:
            db.session.rollback()
            # Concurrent requests may have already recorded this user's Snap.
            snap = Snap.query.filter_by(user_id=g.user.id).first()
            if snap is None:
                raise
    return jsonify(status="success", message="Universe restored.",
                   snapped_at=snap.created.isoformat(), restored=True)


@app.get("/api/snap/status")
def api_snap_status():
    if not g.user:
        return jsonify(snapped=False, snapped_at=None)
    if is_team_mode() and g.user.team_id:
        snap = Snap.query.filter(or_(Snap.team_id == g.user.team_id, Snap.user_id == g.user.id)).first()
    else:
        snap = Snap.query.filter_by(user_id=g.user.id).first()
    return jsonify(snapped=bool(snap),
                   snapped_at=snap.created.isoformat() if snap else None)


@app.get("/api/live-stats")
def api_live_stats():
    global _live_stats_cache
    now_ts = time.time()
    scoreboard_is_visible = get_setting("scoreboard_visible") == "1"
    is_admin = bool(g.user and g.user.is_admin)
    cache_key = f"{scoreboard_is_visible}:{is_admin}"

    cached = _live_stats_cache.get(cache_key)
    if cached and (now_ts - cached["ts"] < 4.0):
        data = dict(cached["data"])
        data["server_time"] = now().isoformat()
        return jsonify(data)

    is_team = get_setting("team_mode") == "1"
    operators = Team.query.count() if is_team else User.query.filter_by(is_admin=False).count()
    flags_captured = (db.session.query(func.count(Solve.id))
                      .join(User, User.id == Solve.user_id)
                      .filter(User.is_admin.is_(False)).scalar() or 0)
    all_rows = leaderboard_rows()
    stones_mounted = sum(sum(1 for v in r.get("stones", {}).values() if v) for r in all_rows)
    if scoreboard_is_visible or is_admin:
        top_three = [dict(rank=rank, name=row["name"], score=row["score"])
                     for rank, row in enumerate(all_rows[:3], start=1)]
    else:
        top_three = []
    data = dict(operators=operators, flags_captured=flags_captured,
                stones_mounted=stones_mounted, top_three=top_three)
    _live_stats_cache[cache_key] = {"ts": now_ts, "data": data}
    data["server_time"] = now().isoformat()
    return jsonify(data)


@app.get("/api/stones/<stone_key>/solves")
@login_required
def api_stone_solves(stone_key):
    stone = next((s for s in STONES if s["key"] == stone_key), None)
    if stone is None:
        return jsonify(status="error", message="Stone not found."), 404
    solves = (db.session.query(Challenge, func.min(Solve.solved_at))
              .join(Solve, Solve.challenge_id == Challenge.id)
              .filter(Challenge.category == stone["cat"],
                      Challenge.visible.is_(True), challenge_started_clause()))
    if is_team_mode():
        solves = (solves.join(User, User.id == Solve.user_id)
                  .filter(User.team_id == g.user.team_id, User.is_admin.is_(False)))
        if not g.user.team_id:
            solves = solves.filter(Solve.id.is_(None))
    else:
        solves = solves.filter(Solve.user_id == g.user.id)
    rows = solves.group_by(Challenge.id).order_by(func.min(Solve.solved_at), Challenge.id).all()
    unlocked = next(s["unlocked"] for s in stone_progress(g.user) if s["key"] == stone_key)
    return jsonify(
        key=stone_key, name=stone["name"], cat=stone["cat"], color=stone["color"],
        solved_challenges=[dict(id=ch.id, title=ch.title, points=ch.points,
                                solved_at=solved_at.isoformat()) for ch, solved_at in rows],
        mounted=bool(unlocked),
    )


@app.post("/api/vormir/sacrifice")
@login_required
def api_vormir_sacrifice():
    soul_sec_state, _ = get_sector_state("soul")
    if soul_sec_state != "live" and not g.user.is_admin:
        return jsonify(
            ok=False,
            status="locked" if soul_sec_state == "locked" else "scheduled",
            message="The Soul Stone sector is currently locked by command." if soul_sec_state == "locked" else "The Soul Stone sector has not dropped yet."
        ), 403

    if not has_sacrificial_stone(g.user) and not g.user.is_admin:
        return jsonify(
            ok=False,
            status="error",
            message="You need at least 1 stone (Power, Space, Reality, or Mind) to unlock the Soul Stone challenge."
        ), 400

    active_sac = get_user_sacrifice(g.user)
    if not active_sac:
        # Check if we have a pending sacrifice record for this player/team
        query = Sacrifice.query
        if is_team_mode() and g.user.team_id:
            sac = query.filter_by(team_id=g.user.team_id, restored=False).order_by(Sacrifice.id.desc()).first()
        else:
            sac = query.filter_by(user_id=g.user.id, restored=False).order_by(Sacrifice.id.desc()).first()

        if sac:
            sac.active = True
            active_sac = sac
        else:
            chosen = get_designated_sacrificial_stone(g.user)
            team_id = g.user.team_id if is_team_mode() else None
            active_sac = Sacrifice(
                user_id=g.user.id,
                team_id=team_id,
                sacrificed_stone=chosen,
                active=True,
                restored=False
            )
            db.session.add(active_sac)
        db.session.commit()
        invalidate_leaderboard_cache()

    stones = stone_progress(g.user)
    collected = sum(1 for s in stones if s["unlocked"])

    ova_url = get_setting("soul_ova_url")
    if not ova_url:
        soul_ch = Challenge.query.filter_by(category="Soul Stone").filter(Challenge.file_name.isnot(None)).first()
        if soul_ch:
            ova_url = url_for("challenge_download", cid=soul_ch.id)
        else:
            ova_url = "#"

    cred_dict = dict(
        ova_url=ova_url,
        download_url=ova_url,
        ova_filename=get_setting("soul_ova_filename"),
        filename=get_setting("soul_ova_filename"),
        ova_filesize=get_setting("soul_ova_filesize"),
        filesize=get_setting("soul_ova_filesize"),
        vm_user=get_setting("soul_vm_user"),
        username=get_setting("soul_vm_user"),
        vm_pass=get_setting("soul_vm_pass"),
        password=get_setting("soul_vm_pass"),
        vm_scenario=get_setting("soul_vm_scenario"),
        scenario=get_setting("soul_vm_scenario"),
    )

    sac_name = active_sac.sacrificed_stone.capitalize()

    return jsonify(
        ok=True,
        status="sacrificed",
        message="Sacrifice confirmed! Your %s Stone has been temporarily traded for the Soul Stone challenge." % sac_name,
        sacrificed_stone=active_sac.sacrificed_stone,
        credentials=cred_dict,
        appliance=cred_dict,
        stones=stones,
        stones_collected=collected
    )


@app.get("/api/vormir/status")
@login_required
def api_vormir_status():
    has_corner = has_cornerstone_stones(g.user)
    active_sac = get_user_sacrifice(g.user)
    sac_hist = get_sacrifice_history(g.user)
    desig_stone = get_designated_sacrificial_stone(g.user) if has_corner else "mind"
    sac_stone_key = active_sac.sacrificed_stone if active_sac else (sac_hist.sacrificed_stone if sac_hist else desig_stone)
    stones = stone_progress(g.user)
    soul_stone = next((s for s in stones if s["key"] == "soul"), None)
    soul_unlocked = bool(soul_stone and soul_stone["unlocked"])
    is_active_sac = bool(active_sac and active_sac.active and not active_sac.restored)

    creds = None
    if is_active_sac or soul_unlocked:
        ova_url = get_setting("soul_ova_url")
        if not ova_url:
            soul_ch = Challenge.query.filter_by(category="Soul Stone").filter(Challenge.file_name.isnot(None)).first()
            if soul_ch:
                ova_url = url_for("challenge_download", cid=soul_ch.id)
            else:
                ova_url = "#"

        creds = dict(
            ova_url=ova_url,
            ova_filename=get_setting("soul_ova_filename"),
            ova_filesize=get_setting("soul_ova_filesize"),
            ova_sha256=get_setting("soul_ova_sha256"),
            vm_user=get_setting("soul_vm_user"),
            vm_pass=get_setting("soul_vm_pass"),
            vm_scenario=get_setting("soul_vm_scenario"),
        )

    return jsonify(
        has_cornerstones=has_corner,
        is_sacrificed=is_active_sac,
        sacrificed_stone=sac_stone_key,
        designated_stone=desig_stone,
        soul_unlocked=soul_unlocked,
        credentials=creds
    )


@app.post("/api/vormir/reset")
@login_required
def api_vormir_reset():
    if not g.user.is_admin:
        return jsonify(status="error", message="Admin only"), 403
    Sacrifice.query.filter_by(user_id=g.user.id).delete()
    if g.user.team_id:
        Sacrifice.query.filter_by(team_id=g.user.team_id).delete()
    db.session.commit()
    invalidate_leaderboard_cache()
    stones = stone_progress(g.user)
    return jsonify(
        status="ok",
        message="Sacrifice reset successfully.",
        stones=stones,
        stones_collected=sum(1 for s in stones if s["unlocked"])
    )


@app.route("/")
def index():
    at = now()
    stats = dict(
        challenges=Challenge.query.filter(Challenge.visible.is_(True),
                                          challenge_live_clause(at)).count(),
        upcoming=Challenge.query.filter(Challenge.visible.is_(True),
                                        Challenge.start_at > at).count(),
        players=User.query.filter_by(is_admin=False).count(),
        teams=Team.query.count(),
        solves=Solve.query.count(),
    )
    categories = (db.session.query(Challenge.category, func.count(Challenge.id))
                  .filter(Challenge.visible.is_(True), challenge_live_clause(at))
                  .group_by(Challenge.category)
                  .order_by(func.count(Challenge.id).desc(), Challenge.category)
                  .all())
    return render_template("index.html", stats=stats, categories=categories)


@app.route("/rules")
def rules():
    return render_template("rules.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("challenges"))
    if get_setting("registration_open") != "1":
        flash("Registration is closed.", "error")
        return redirect(url_for("login"))
    if request.method == "POST":
        client_ip = get_client_ip()
        allowed_reg, retry_reg = allow_rate_limit("register:" + client_ip, 5, 600)
        if not allowed_reg:
            flash(f"Too many registration attempts. Please wait {retry_reg} seconds.", "error")
            resp = make_response(render_template("register.html", form=request.form), 429)
            resp.headers["Retry-After"] = str(retry_reg)
            return resp
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        error = None
        if not USERNAME_RE.match(username):
            error = "Username must be 3–24 characters: letters, numbers, _ or -."
        elif not EMAIL_RE.match(email) or len(email) > 120:
            error = "Enter a valid email address."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        elif password != request.form.get("confirm", ""):
            error = "Passwords don't match."
        elif User.query.filter(func.lower(User.username) == username.lower()).first():
            error = "That username is taken."
        elif User.query.filter_by(email=email).first():
            error = "That email is already registered."
        if error:
            flash(error, "error")
            return render_template("register.html", form=request.form), 400
        user = User(username=username, email=email,
                    password_hash=generate_password_hash(password))
        db.session.add(user)
        db.session.commit()
        invalidate_leaderboard_cache()
        session.clear()
        session["uid"] = user.id
        flash("Welcome aboard. Pick a challenge to start.", "ok")
        next_url = request.args.get("next") or request.form.get("next")
        if next_url and next_url.startswith("/") and not next_url.startswith("//") and not next_url.startswith("/\\"):
            return redirect(next_url)
        return redirect(url_for("challenges"))
    return render_template("register.html", form={})


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("challenges"))
    if request.method == "POST":
        client_ip = get_client_ip()
        name = request.form.get("username", "").strip().lower()
        pw = request.form.get("password", "")

        # 1. Overall IP request flood control (max 15 attempts in 60s)
        allowed_req, retry_req = allow_rate_limit("login_req:" + client_ip, 15, 60)
        if not allowed_req:
            flash(f"Too many login attempts. Please wait {retry_req} seconds.", "error")
            resp = make_response(render_template("login.html"), 429)
            resp.headers["Retry-After"] = str(retry_req)
            return resp

        # 2. IP failed attempts throttle (max 5 failed attempts in 300s / 5 minutes)
        allowed_ip, retry_ip = check_rate_limit("login_fail_ip:" + client_ip, 5, 300)
        if not allowed_ip:
            flash(f"Too many failed login attempts from your IP. Account access throttled for {retry_ip} seconds.", "error")
            resp = make_response(render_template("login.html"), 429)
            resp.headers["Retry-After"] = str(retry_ip)
            return resp

        # 3. Account username failed attempts lockout (max 5 failed attempts in 600s / 10 minutes)
        if name:
            allowed_user, retry_user = check_rate_limit("login_fail_user:" + name, 5, 600)
            if not allowed_user:
                flash(f"Account '{name}' is temporarily locked due to multiple failed login attempts. Try again in {retry_user} seconds.", "error")
                resp = make_response(render_template("login.html"), 429)
                resp.headers["Retry-After"] = str(retry_user)
                return resp

        user = User.query.filter(func.lower(User.username) == name).first()
        ok = check_password_hash(user.password_hash if user else DUMMY_HASH, pw)
        if user and ok:
            # Clear failure counters on successful login
            reset_rate_limit("login_fail_ip:" + client_ip)
            if name:
                reset_rate_limit("login_fail_user:" + name)

            session.clear()
            session["uid"] = user.id
            next_url = request.args.get("next") or request.form.get("next")
            if next_url and next_url.startswith("/") and not next_url.startswith("//") and not next_url.startswith("/\\"):
                return redirect(next_url)
            return redirect(url_for("admin_dashboard" if user.is_admin else "challenges"))

        # Authentication failed: increment failure counters
        record_rate_limit_hit("login_fail_ip:" + client_ip)
        if name:
            record_rate_limit_hit("login_fail_user:" + name)

        flash("Wrong username or password.", "error")
        return render_template("login.html"), 401
    return render_template("login.html")


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/challenges")
@login_required
def challenges():
    items = (Challenge.query.filter_by(visible=True)
             .order_by(Challenge.category, Challenge.points, Challenge.id).all())
    if is_team_mode():
        solved = team_solved_ids(g.user.team)
        score = team_score(g.user.team)
    else:
        solved = {s.challenge_id for s in Solve.query.filter_by(user_id=g.user.id)}
        score = sum(c.points for c in items if c.id in solved)
    groups = {}
    for c in items:
        groups.setdefault(c.category, []).append(c)
    order = {cat: i for i, cat in enumerate(STONE_CATS)}
    groups = dict(sorted(groups.items(),
                         key=lambda kv: (order.get(kv[0], len(order)), kv[0])))
    user_rows = leaderboard_rows()
    user_rank = "-"
    target_id = (g.user.team_id if is_team_mode() else g.user.id)
    for idx, row in enumerate(user_rows, start=1):
        if target_id and row.get("id") == target_id:
            user_rank = idx
            break
    first_bloods = (
        db.session.query(
            Solve.challenge_id,
            User.username,
            Solve.solved_at
        )
        .join(User, User.id == Solve.user_id)
        .filter(User.is_admin.is_(False))
        .order_by(Solve.challenge_id, Solve.solved_at.asc())
        .all()
    )
    first_blood_map = {}
    for cid, uname, sat in first_bloods:
        if cid not in first_blood_map:
            first_blood_map[cid] = {"username": uname, "solved_at": sat.strftime("%d %b %H:%M UTC")}

    solve_counts = dict(
        db.session.query(Solve.challenge_id, func.count(Solve.id))
        .join(User, User.id == Solve.user_id)
        .filter(User.is_admin.is_(False))
        .group_by(Solve.challenge_id)
        .all()
    )

    return render_template("challenges.html", groups=groups, solved=solved, score=score,
                           rank=user_rank, total_ranked=len(user_rows),
                           first_blood_map=first_blood_map, solve_counts=solve_counts)


@app.route("/gauntlet")
def gauntlet():
    """Redirect legacy /gauntlet path to the embedded Gauntlet inside Challenges Arena."""
    return redirect(url_for("challenges", _anchor="stone-panel"), code=302)


@app.post("/challenges/<int:cid>/submit")
@login_required
def submit(cid):
    ch = db.session.get(Challenge, cid)
    if not ch or not ch.visible:
        return jsonify(status="error", message="Challenge not found."), 404
    state = ch.state
    if state != "live" and not g.user.is_admin:
        if state == "scheduled":
            return jsonify(status="scheduled",
                           message="This challenge has not started yet."), 409
        return jsonify(status="ended",
                       message="This challenge has ended."), 410

    # Enforce global competition start and end window
    if not g.user.is_admin:
        ev_start_str = get_setting("event_start")
        if ev_start_str:
            try:
                cleaned = ev_start_str.replace("Z", "+00:00") if ev_start_str.endswith("Z") else ev_start_str
                ev_start = datetime.fromisoformat(cleaned)
                if ev_start.tzinfo:
                    ev_start = ev_start.astimezone(timezone.utc).replace(tzinfo=None)
                if now() < ev_start:
                    return jsonify(status="scheduled",
                                   message="The competition has not started yet."), 409
            except Exception:
                pass
        ev_end_str = get_setting("event_end")
        if ev_end_str:
            try:
                cleaned = ev_end_str.replace("Z", "+00:00") if ev_end_str.endswith("Z") else ev_end_str
                ev_end = datetime.fromisoformat(cleaned)
                if ev_end.tzinfo:
                    ev_end = ev_end.astimezone(timezone.utc).replace(tzinfo=None)
                if now() > ev_end:
                    return jsonify(status="ended",
                                   message="The competition has ended. Submissions are closed."), 410
            except Exception:
                pass

    # Enforce sector-level release schedule & lockdown
    s_info = STONE_BY_CAT.get(ch.category)
    if s_info and not g.user.is_admin:
        sec_state, _ = get_sector_state(s_info["key"])
        if sec_state != "live":
            if sec_state == "locked":
                return jsonify(status="locked",
                               message="This sector is currently locked by command."), 403
            return jsonify(status="scheduled",
                           message="This sector has not been deployed yet."), 409
    if is_team_mode() and not g.user.is_admin and not g.user.team_id:
        return jsonify(status="team",
                       message="Join or create a team before submitting flags."), 400

    client_ip = request.remote_addr or "127.0.0.1"

    # Multi-tier Rate Limiting
    # 1. Per-Challenge limit: max 3 attempts per 30 seconds on the same challenge
    ok_cid, wait_cid = allow_rate_limit(f"flag_cid:{g.user.id}:{ch.id}", 3, 30)
    if not ok_cid:
        return jsonify(
            status="ratelimit",
            message=f"Slow down. Challenge limit reached. Retry in {wait_cid}s.",
            retry_after=wait_cid
        ), 429

    # 2. Per-User global limit: max 5 attempts per 60 seconds (Rule 3: Submission Throttling)
    ok_user, wait_user = allow_rate_limit(f"flag_user:{g.user.id}", 5, 60)
    if not ok_user:
        return jsonify(
            status="ratelimit",
            message=f"Submission limit reached (max 5 attempts per minute per player). Cooldown active: {wait_user}s.",
            retry_after=wait_user
        ), 429

    # 3. Per-IP limit: max 20 attempts per 60 seconds
    ok_ip, wait_ip = allow_rate_limit(f"flag_ip:{client_ip}", 20, 60)
    if not ok_ip:
        return jsonify(
            status="ratelimit",
            message=f"Rate limit exceeded from this IP address. Retry in {wait_ip}s.",
            retry_after=wait_ip
        ), 429

    data = request.get_json(silent=True) or {}
    raw_flag = str(data.get("flag", "")).strip()
    submitted = raw_flag.strip("'\"`")
    if not submitted:
        return jsonify(status="error", message="Enter a flag."), 400

    team = g.user.team if is_team_mode() and g.user.team_id else None
    if team:
        already = (db.session.query(Solve.id)
                   .join(User, User.id == Solve.user_id)
                   .filter(Solve.challenge_id == ch.id,
                           User.team_id == team.id,
                           User.is_admin.is_(False)).first())
    else:
        already = Solve.query.filter_by(user_id=g.user.id, challenge_id=ch.id).first()
    if already:
        try:
            db.session.add(Submission(
                challenge_id=ch.id, user_id=g.user.id, team_id=(team.id if team else None),
                ip_address=client_ip, provided_flag=submitted[:255], status="already_solved"
            ))
            db.session.commit()
            invalidate_leaderboard_cache()
        except Exception:
            db.session.rollback()
        message = ("Your team already solved this one." if team
                   else "You already solved this one.")
        return jsonify(status="already", message=message)

    if ch.category == "Soul Stone":
        if not has_cornerstone_stones(g.user) and not g.user.is_admin:
            return jsonify(
                status="wrong",
                message="The Altar of Vormir is locked. You need at least 1 stone (Power, Space, Reality, or Mind) to unlock it."
            )
        active_sac = get_user_sacrifice(g.user)
        sac_hist = get_sacrifice_history(g.user)
        if not active_sac and not (sac_hist and sac_hist.restored) and not g.user.is_admin:
            desig = get_designated_sacrificial_stone(g.user)
            return jsonify(
                status="wrong",
                message="The Soul Stone requires a sacrifice. Trade your %s Stone at the Altar of Vormir to unlock this challenge." % desig.capitalize()
            )

    if not hmac.compare_digest(submitted.encode(), ch.flag.encode()):
        try:
            db.session.add(Submission(
                challenge_id=ch.id, user_id=g.user.id, team_id=(team.id if team else None),
                ip_address=client_ip, provided_flag=submitted[:255], status="wrong"
            ))
            db.session.commit()
            invalidate_leaderboard_cache()
        except Exception:
            db.session.rollback()
        return jsonify(status="wrong", message="Incorrect flag.")
    try:
        db.session.add(Solve(user_id=g.user.id, challenge_id=ch.id))
        db.session.add(Submission(
            challenge_id=ch.id, user_id=g.user.id, team_id=(team.id if team else None),
            ip_address=client_ip, provided_flag=submitted[:255], status="correct"
        ))
        db.session.commit()
        invalidate_leaderboard_cache()
    except IntegrityError:
        db.session.rollback()
        message = ("Your team already solved this one." if team
                   else "You already solved this one.")
        return jsonify(status="already", message=message)

    restored_stone = None
    covenant_fulfilled = False
    if ch.category == "Soul Stone":
        active_sac = get_user_sacrifice(g.user)
        if active_sac:
            active_sac.restored = True
            active_sac.active = False
            active_sac.restored_at = now()
            restored_stone = active_sac.sacrificed_stone
            covenant_fulfilled = True
            db.session.commit()
        invalidate_leaderboard_cache()

    message = "Correct! +%d points." % ch.points
    if covenant_fulfilled:
        message = "✦ Soul Stone unlocked (+%d pts)! Your %s Stone has also been returned to your Gauntlet." % (ch.points, restored_stone.capitalize())
    elif g.user.is_admin:
        message = "Correct! Admin solves don't count on the scoreboard."
    elif team:
        message = "Correct! +%d points for %s." % (ch.points, team.name)
    payload = dict(status="correct", message=message, points=ch.points)
    if covenant_fulfilled:
        payload["covenant_fulfilled"] = True
        payload["restored_stone"] = restored_stone
    payload.update(stone_payload(g.user))
    return jsonify(**payload)


@app.get("/challenges/<int:cid>/download")
@login_required
def challenge_download(cid):
    """Serve challenge attachments as a forced download under a safe name."""
    ch = db.session.get(Challenge, cid)
    if not ch or not ch.file_name or (not ch.visible and not g.user.is_admin):
        abort(404)
    if ch.state != "live" and not g.user.is_admin:
        abort(404)
    s_info = STONE_BY_CAT.get(ch.category)
    if s_info and not g.user.is_admin:
        sec_state, _ = get_sector_state(s_info["key"])
        if sec_state != "live":
            abort(404)
    if is_team_mode() and not g.user.is_admin and not g.user.team_id:
        abort(404)
    if ch.category == "Soul Stone" and not g.user.is_admin:
        active_sac = get_user_sacrifice(g.user)
        sac_hist = get_sacrifice_history(g.user)
        if not active_sac and not (sac_hist and sac_hist.restored):
            abort(403)
    stored = os.path.basename(ch.file_name)
    path = os.path.join(CHALLENGE_UPLOAD_DIR, stored)
    if not os.path.isfile(path):
        abort(404)
    return send_from_directory(
        CHALLENGE_UPLOAD_DIR, stored, as_attachment=True,
        download_name=ch.file_original or stored)


@app.route("/scoreboard")
@login_required
def scoreboard():
    visible = get_setting("scoreboard_visible") == "1"
    if not visible and not (g.user and g.user.is_admin):
        abort(404)
    return render_template("scoreboard.html", rows=leaderboard_rows(g.user),
                           scoreboard_visible=visible)


@app.get("/api/scoreboard")
@login_required
def api_scoreboard():
    visible = get_setting("scoreboard_visible") == "1"
    if not visible and not (g.user and g.user.is_admin):
        return jsonify(error="Scoreboard is currently hidden."), 403
    rows = leaderboard_rows(g.user)
    serialized = []
    for r in rows:
        serialized.append({
            "id": r["id"],
            "name": r["name"],
            "score": r["score"],
            "solves": r["solves"],
            "last": r["last"].isoformat() if r.get("last") else None,
            "is_me": r.get("is_me", False),
            "stones": r.get("stones", {})
        })
    return jsonify(rows=serialized, visible=visible)




# --------------------------------------------------------------------------
# Player Profile Routes
# --------------------------------------------------------------------------
@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    return render_user_profile(g.user.id)


@app.route("/profile/<int:uid>", methods=["GET", "POST"])
@login_required
def user_profile(uid):
    return render_user_profile(uid)


def render_user_profile(uid):
    target_user = db.session.get(User, uid) or abort(404)
    is_self = bool(g.user and g.user.id == target_user.id)
    is_admin = bool(g.user and g.user.is_admin)

    # Remediation for IDOR / Horizontal Privilege Escalation:
    # Restrict profile access so players can only view their own profile.
    # Platform administrators retain audit access.
    if not (is_self or is_admin):
        abort(403)

    if request.method == "POST":
        if not is_self:
            abort(403)
        curr_pw = request.form.get("current_password", "")
        new_pw = request.form.get("new_password", "")
        conf_pw = request.form.get("confirm_password", "")
        if not check_password_hash(target_user.password_hash, curr_pw):
            flash("Current password is incorrect.", "error")
        elif len(new_pw) < 8:
            flash("New password must be at least 8 characters long.", "error")
        elif new_pw != conf_pw:
            flash("New password confirmation does not match.", "error")
        else:
            target_user.password_hash = generate_password_hash(new_pw)
            db.session.commit()
            flash("Password updated successfully.", "ok")
            return redirect(url_for("profile"))

    solves_query = (db.session.query(Challenge, Solve.solved_at)
                    .join(Solve, Solve.challenge_id == Challenge.id)
                    .filter(Solve.user_id == target_user.id, Challenge.visible.is_(True))
                    .order_by(Solve.solved_at.desc()).all())

    score = sum(ch.points for ch, _ in solves_query)
    stones = stone_progress(target_user)

    user_rows = leaderboard_rows()
    rank = "-"
    target_id = (target_user.team_id if is_team_mode() else target_user.id)
    for idx, row in enumerate(user_rows, start=1):
        if target_id and row.get("id") == target_id:
            rank = idx
            break

    snap_rec = Snap.query.filter_by(user_id=target_user.id).first()

    category_breakdown = {}
    for s in stones:
        category_breakdown[s["cat"]] = {
            "solved": s["solved"],
            "required": s["required"],
            "unlocked": s["unlocked"]
        }

    return render_template(
        "profile.html",
        user=target_user,
        is_self=is_self,
        score=score,
        rank=rank,
        solves=solves_query,
        stones=stones,
        category_breakdown=category_breakdown,
        snap=snap_rec
    )

# --------------------------------------------------------------------------
# Teams
# --------------------------------------------------------------------------
@app.get("/team")
@login_required
def team_home():
    members = []
    if g.user.team_id:
        members = (User.query.filter_by(team_id=g.user.team_id)
                   .order_by(User.created, User.id).all())
    teams = (db.session.query(Team, func.count(User.id))
             .outerjoin(User, User.team_id == Team.id)
             .group_by(Team.id)
             .order_by(Team.created).all())
    return render_template("team.html", team=g.user.team, members=members,
                           teams=teams)


@app.post("/team/create")
@login_required
def team_create():
    if not is_team_mode():
        flash("Team mode is off. Ask an admin to enable it first.", "error")
        return redirect(url_for("team_home"))
    if not allow(f"team_create:{g.user.id}", 4, 600):
        flash("Too many teams created recently. Please wait.", "error")
        return redirect(url_for("team_home"))
    if g.user.team_id:
        flash("Leave your current team before creating another.", "error")
        return redirect(url_for("team_home"))
    name = request.form.get("name", "").strip()
    if not TEAM_NAME_RE.match(name):
        flash("Team name must be 3–40 characters: letters, numbers, spaces, . _ or -.", "error")
    elif Team.query.filter(func.lower(Team.name) == name.lower()).first():
        flash("That team name is already taken.", "error")
    else:
        team = Team(name=name, invite_code=new_invite_code(), created_by=g.user.id)
        db.session.add(team)
        db.session.flush()
        g.user.team_id = team.id
        db.session.commit()
        invalidate_leaderboard_cache()
        flash("Team created. Share the invite code with your crew.", "ok")
        return redirect(url_for("team_home"))
    return redirect(url_for("team_home"))


@app.post("/team/join")
@login_required
def team_join():
    if not is_team_mode():
        flash("Team mode is off. Ask an admin to enable it first.", "error")
        return redirect(url_for("team_home"))
    ip = request.remote_addr or "127.0.0.1"
    if not allow(f"team_join:{g.user.id}", 6, 300) or not allow(f"team_join_ip:{ip}", 12, 300):
        flash("Too many team join attempts. Slow down.", "error")
        return redirect(url_for("team_home"))
    if g.user.team_id:
        flash("Leave your current team before joining another.", "error")
        return redirect(url_for("team_home"))
    code = request.form.get("invite_code", "").strip().lower()
    team = Team.query.filter(func.lower(Team.invite_code) == code).first() if code else None
    if not team:
        flash("No team matches that invite code.", "error")
    elif team.member_count >= MAX_TEAM_SIZE:
        flash("That team is full (teams are limited to 2–3 players).", "error")
    else:
        g.user.team_id = team.id
        db.session.commit()
        invalidate_leaderboard_cache()
        flash("Joined %s." % team.name, "ok")
        return redirect(url_for("team_home"))
    return redirect(url_for("team_home"))


@app.post("/team/leave")
@login_required
def team_leave():
    team = g.user.team
    if not team:
        flash("You are not on a team.", "error")
        return redirect(url_for("team_home"))
    name = team.name
    remove_user_from_team(g.user)
    db.session.commit()
    invalidate_leaderboard_cache()
    flash("You left %s." % name, "ok")
    return redirect(url_for("team_home"))


@app.post("/team/rename")
@login_required
def team_rename():
    team = g.user.team
    if not team or team.created_by != g.user.id:
        abort(403)
    name = request.form.get("name", "").strip()
    if not TEAM_NAME_RE.match(name):
        flash("Team name must be 3–40 characters: letters, numbers, spaces, . _ or -.", "error")
    elif Team.query.filter(func.lower(Team.name) == name.lower(),
                           Team.id != team.id).first():
        flash("That team name is already taken.", "error")
    else:
        team.name = name
        db.session.commit()
        invalidate_leaderboard_cache()
        flash("Team renamed.", "ok")
    return redirect(url_for("team_home"))


@app.post("/team/invite")
@login_required
def team_invite():
    team = g.user.team
    if not team or team.created_by != g.user.id:
        abort(403)
    team.invite_code = new_invite_code()
    db.session.commit()
    flash("Invite code regenerated. The old code no longer works.", "ok")
    return redirect(url_for("team_home"))


@app.post("/team/members/<int:uid>/remove")
@login_required
def team_remove_member(uid):
    team = g.user.team
    if not team or team.created_by != g.user.id:
        abort(403)
    member = db.session.get(User, uid) or abort(404)
    if member.team_id != team.id:
        abort(404)
    if member.id == g.user.id:
        flash("Use Leave team if you want to leave yourself.", "error")
        return redirect(url_for("team_home"))
    remove_user_from_team(member)
    db.session.commit()
    invalidate_leaderboard_cache()
    flash("%s was removed from the team." % member.username, "ok")
    return redirect(url_for("team_home"))


@app.post("/team/disband")
@login_required
def team_disband():
    team = g.user.team
    if not team or team.created_by != g.user.id:
        abort(403)
    name = team.name
    disband_team(team)
    db.session.commit()
    invalidate_leaderboard_cache()
    flash("%s was disbanded." % name, "ok")
    return redirect(url_for("team_home"))


# --------------------------------------------------------------------------
# Notifications
# --------------------------------------------------------------------------
@app.get("/notifications")
@login_required
def notifications():
    items = (Notification.query.filter_by(active=True)
             .order_by(Notification.created.desc()).all())
    read_ids = {row.notification_id for row in
                NotificationRead.query.filter_by(user_id=g.user.id).all()}
    unread_ids = {n.id for n in items if n.id not in read_ids}
    for nid in unread_ids:
        db.session.add(NotificationRead(user_id=g.user.id, notification_id=nid))
    if unread_ids:
        db.session.commit()
    return render_template("notifications.html", items=items, unread_ids=unread_ids)


# --------------------------------------------------------------------------
# Admin panel
# --------------------------------------------------------------------------
@app.route("/admin")
@admin_required
def admin_dashboard():
    at = now()
    stats = dict(
        users=User.query.filter_by(is_admin=False).count(),
        teams=Team.query.count(),
        challenges=Challenge.query.count(),
        visible=Challenge.query.filter_by(visible=True).count(),
        live=Challenge.query.filter(Challenge.visible.is_(True),
                                    challenge_live_clause(at)).count(),
        upcoming=Challenge.query.filter(Challenge.visible.is_(True),
                                        Challenge.start_at > at).count(),
        ended=Challenge.query.filter(Challenge.visible.is_(True),
                                      Challenge.end_at <= at).count(),
        files=Challenge.query.filter(Challenge.file_name.isnot(None)).count(),
        solves=Solve.query.count(),
        notifications=Notification.query.filter_by(active=True).count(),
        submissions=Submission.query.count(),
        wrong_submissions=Submission.query.filter_by(status="wrong").count(),
    )
    recent = Solve.query.order_by(Solve.solved_at.desc()).limit(10).all()
    return render_template("admin/dashboard.html", stats=stats, recent=recent)


@app.route("/admin/challenges")
@admin_required
def admin_challenges():
    items = Challenge.query.order_by(Challenge.category, Challenge.points).all()
    counts = dict(db.session.query(Solve.challenge_id, func.count(Solve.id))
                  .group_by(Solve.challenge_id).all())
    soul_ch = Challenge.query.filter_by(category="Soul Stone").first()
    return render_template("admin/challenges.html", items=items, counts=counts,
                           soul_ch=soul_ch,
                           soul_ova_filename=get_setting("soul_ova_filename") or "Vormir_RedSkull_Ransomware.ova",
                           soul_ova_filesize=get_setting("soul_ova_filesize") or "1.8 GB")


def fill_challenge(ch):
    """Validate the form and copy text fields onto ch. Returns an error or None."""
    f = request.form
    title = f.get("title", "").strip()
    category = f.get("category", "").strip() or "General"
    flag = f.get("flag", "").strip()
    url = f.get("url", "").strip()
    try:
        points = int(f.get("points", ""))
    except ValueError:
        return "Points must be a whole number."
    if not title or len(title) > 120:
        return "Title is required (max 120 characters)."
    if len(category) > 40:
        return "Category is too long (max 40 characters)."
    if not 1 <= points <= 10000:
        return "Points must be between 1 and 10000."
    if not flag or len(flag) > 255:
        return "Flag is required (max 255 characters)."
    if url and (urlparse(url).scheme not in ("http", "https") or len(url) > 500):
        return "The resource link must start with http:// or https://."
    hints = f.get("hints", "").strip()
    if len(hints) > 2000:
        return "Hints are too long (max 2000 characters)."
    try:
        start_at = parse_datetime_field(f.get("start_at"))
        end_at = parse_datetime_field(f.get("end_at"))
    except ValueError:
        return "Start and end times must be valid dates."
    if start_at and end_at and end_at <= start_at:
        return "The end time must be after the start time."
    ch.title, ch.category, ch.points, ch.flag = title, category, points, flag
    ch.description = f.get("description", "").strip()
    ch.hints = hints or None
    ch.url = url or None
    ch.start_at = start_at
    ch.end_at = end_at
    ch.visible = f.get("visible") == "1"
    return None


def remove_challenge_file(ch):
    """Delete an attachment from disk and clear it from the record."""
    if ch.file_name:
        path = os.path.join(CHALLENGE_UPLOAD_DIR, os.path.basename(ch.file_name))
        try:
            if os.path.isfile(path):
                os.remove(path)
        except OSError:
            pass
    ch.file_name = ch.file_original = None
    ch.file_size = None


def save_challenge_file(ch):
    """Apply an uploaded attachment (or removal). Returns an error or None."""
    upload = request.files.get("attachment")
    if upload and upload.filename:
        data = upload.read()
        if not data:
            return "The selected file is empty. Choose another file."
        if len(data) > MAX_ATTACHMENT_BYTES:
            return "Attachment is too large (max 25 MB)."
        original = secure_filename(upload.filename) or "attachment"
        root, ext = os.path.splitext(original)
        ext = ext[:16]
        original = (root[:120] or "attachment") + ext
        stored = secrets.token_hex(16) + ext.lower()
        try:
            with open(os.path.join(CHALLENGE_UPLOAD_DIR, stored), "xb") as f:
                f.write(data)
        except FileExistsError:
            stored = secrets.token_hex(16) + ext.lower()
            with open(os.path.join(CHALLENGE_UPLOAD_DIR, stored), "xb") as f:
                f.write(data)
        except OSError:
            return "The file could not be saved. Try again."
        remove_challenge_file(ch)
        ch.file_name = stored
        ch.file_original = original
        ch.file_size = len(data)
    elif request.form.get("remove_file") == "1":
        remove_challenge_file(ch)
    return None


@app.route("/admin/challenges/new", methods=["GET", "POST"])
@admin_required
def admin_challenge_new():
    ch = Challenge(visible=True, points=100, flag="")
    if request.method == "POST":
        err = fill_challenge(ch)
        if not err:
            err = save_challenge_file(ch)
        if err:
            flash(err, "error")
        else:
            db.session.add(ch)
            db.session.commit()
            invalidate_leaderboard_cache()
            flash("Challenge created.", "ok")
            return redirect(url_for("admin_challenges"))
    return render_template("admin/challenge_form.html", ch=ch, is_new=True,
                           categories=categories())


@app.route("/admin/challenges/<int:cid>/edit", methods=["GET", "POST"])
@admin_required
def admin_challenge_edit(cid):
    ch = db.session.get(Challenge, cid) or abort(404)
    if request.method == "POST":
        err = fill_challenge(ch)
        if not err:
            err = save_challenge_file(ch)
        if err:
            flash(err, "error")
            db.session.rollback()
        else:
            db.session.commit()
            invalidate_leaderboard_cache()
            flash("Challenge saved.", "ok")
            return redirect(url_for("admin_challenges"))
    return render_template("admin/challenge_form.html", ch=ch, is_new=False,
                           categories=categories())


@app.post("/admin/challenges/<int:cid>/toggle")
@admin_required
def admin_challenge_toggle(cid):
    ch = db.session.get(Challenge, cid) or abort(404)
    ch.visible = not ch.visible
    db.session.commit()
    invalidate_leaderboard_cache()
    flash("'%s' is now %s." % (ch.title, "visible" if ch.visible else "hidden"), "ok")
    return redirect(url_for("admin_challenges"))


@app.post("/admin/challenges/hide-placeholders")
@admin_required
def admin_challenges_hide_placeholders():
    """Admin-reviewed non-destructive hiding of confirmed sample/demo challenges.
    Preserves all records, solves, and flags without database deletion."""
    seed_titles = {s[1] for s in SEED_CHALLENGES}
    updated = 0
    for ch in Challenge.query.all():
        if (ch.title in seed_titles or "[Placeholder]" in ch.title) and ch.visible:
            ch.visible = False
            updated += 1
    db.session.commit()
    invalidate_leaderboard_cache()
    flash(f"Admin review applied: {updated} demo/placeholder challenge(s) safely hidden from arena.", "ok")
    return redirect(url_for("admin_challenges"))


@app.post("/admin/challenges/unhide-placeholders")
@admin_required
def admin_challenges_unhide_placeholders():
    """Restore visibility of demo/placeholder challenges if needed."""
    seed_titles = {s[1] for s in SEED_CHALLENGES}
    updated = 0
    for ch in Challenge.query.all():
        if (ch.title in seed_titles or "[Placeholder]" in ch.title) and not ch.visible:
            ch.visible = True
            updated += 1
    db.session.commit()
    invalidate_leaderboard_cache()
    flash(f"Admin review applied: {updated} demo/placeholder challenge(s) restored to visible.", "ok")
    return redirect(url_for("admin_challenges"))


@app.post("/admin/challenges/<int:cid>/delete")
@admin_required
def admin_challenge_delete(cid):
    ch = db.session.get(Challenge, cid) or abort(404)
    remove_challenge_file(ch)
    Submission.query.filter_by(challenge_id=ch.id).delete()
    Solve.query.filter_by(challenge_id=ch.id).delete()
    db.session.delete(ch)
    db.session.commit()
    invalidate_leaderboard_cache()
    flash("Challenge deleted.", "ok")
    return redirect(url_for("admin_challenges"))


# --------------------------------------------------------------------------
# Soul Stone & Vormir Altar Management
# --------------------------------------------------------------------------
@app.route("/admin/soul-stone", methods=["GET", "POST"])
@admin_required
def admin_soul_stone():
    soul_ch = Challenge.query.filter_by(category="Soul Stone").first()

    if request.method == "POST":
        # 1. Update appliance & Vormir settings
        set_setting("soul_ova_url", request.form.get("soul_ova_url", "").strip())
        set_setting("soul_ova_filename", request.form.get("soul_ova_filename", "Vormir_RedSkull_Ransomware.ova").strip())
        set_setting("soul_ova_filesize", request.form.get("soul_ova_filesize", "1.8 GB").strip())
        set_setting("soul_ova_sha256", request.form.get("soul_ova_sha256", "").strip())
        set_setting("soul_vm_user", request.form.get("soul_vm_user", "operator").strip())
        set_setting("soul_vm_pass", request.form.get("soul_vm_pass", "").strip())
        set_setting("soul_vm_scenario", request.form.get("soul_vm_scenario", "").strip())

        sec_state = request.form.get("sector_soul_state", "live")
        set_setting("sector_soul_state", sec_state if sec_state in ("live", "scheduled", "locked") else "live")
        set_setting("sector_soul_release", request.form.get("sector_soul_release", "").strip())

        sac_stone = request.form.get("soul_sacrificed_stone", "mind")
        set_setting("soul_sacrificed_stone", sac_stone if sac_stone in ("mind", "power", "space", "reality") else "mind")

        # 2. Update or create Soul Stone challenge target
        title = request.form.get("title", "").strip()
        flag = request.form.get("flag", "").strip()
        try:
            points = int(request.form.get("points", 1000))
        except (ValueError, TypeError):
            points = 1000

        desc = request.form.get("description", "").strip()
        hints = request.form.get("hints", "").strip() or None
        target_url = request.form.get("url", "").strip() or None
        is_visible = request.form.get("visible") == "1"

        if title and flag:
            if not soul_ch:
                soul_ch = Challenge(
                    category="Soul Stone",
                    title=title,
                    points=points,
                    flag=flag,
                    description=desc,
                    hints=hints,
                    url=target_url,
                    visible=is_visible
                )
                save_challenge_file(soul_ch)
                db.session.add(soul_ch)
            else:
                soul_ch.title = title
                soul_ch.points = points
                soul_ch.flag = flag
                soul_ch.description = desc
                soul_ch.hints = hints
                soul_ch.url = target_url
                soul_ch.visible = is_visible
                save_challenge_file(soul_ch)

        db.session.commit()
        invalidate_leaderboard_cache()
        flash("Soul Stone appliance settings and challenge target updated successfully.", "ok")
        return redirect(url_for("admin_soul_stone"))

    sacrifices = (db.session.query(Sacrifice, User)
                  .outerjoin(User, User.id == Sacrifice.user_id)
                  .order_by(Sacrifice.created.desc()).all())

    active_count = Sacrifice.query.filter_by(active=True, restored=False).count()
    restored_count = Sacrifice.query.filter_by(restored=True).count()
    solves_count = Solve.query.filter_by(challenge_id=soul_ch.id).count() if soul_ch else 0

    return render_template(
        "admin/soul_stone.html",
        soul_ch=soul_ch,
        soul_ova_url=get_setting("soul_ova_url") or "",
        soul_ova_filename=get_setting("soul_ova_filename") or "Vormir_RedSkull_Ransomware.ova",
        soul_ova_filesize=get_setting("soul_ova_filesize") or "1.8 GB",
        soul_ova_sha256=get_setting("soul_ova_sha256") or "",
        soul_vm_user=get_setting("soul_vm_user") or "operator",
        soul_vm_pass=get_setting("soul_vm_pass") or "",
        soul_vm_scenario=get_setting("soul_vm_scenario") or "",
        sector_soul_state=get_setting("sector_soul_state") or "live",
        sector_soul_release=get_setting("sector_soul_release") or "",
        soul_sacrificed_stone=get_setting("soul_sacrificed_stone") or "mind",
        sacrifices=sacrifices,
        active_sacrifices_count=active_count,
        restored_sacrifices_count=restored_count,
        solves_count=solves_count
    )


@app.post("/admin/soul-stone/sacrifices/<int:sid>/delete")
@admin_required
def admin_soul_sacrifice_delete(sid):
    sac = db.session.get(Sacrifice, sid) or abort(404)
    db.session.delete(sac)
    db.session.commit()
    invalidate_leaderboard_cache()
    flash("Sacrifice record removed.", "ok")
    return redirect(url_for("admin_soul_stone"))


@app.post("/admin/soul-stone/sacrifices/reset-all")
@admin_required
def admin_soul_sacrifices_reset_all():
    count = Sacrifice.query.delete()
    db.session.commit()
    invalidate_leaderboard_cache()
    flash(f"All {count} sacrifice records have been reset.", "ok")
    return redirect(url_for("admin_soul_stone"))


def categories():
    """Stone categories first (kept in gauntlet order), then any others."""
    found = {r[0] for r in db.session.query(Challenge.category).distinct().all()}
    return STONE_CATS + sorted(found - set(STONE_CATS))


@app.route("/admin/users")
@admin_required
def admin_users():
    rows = (db.session.query(User, func.count(Solve.id))
            .outerjoin(Solve, Solve.user_id == User.id)
            .group_by(User.id).order_by(User.created).all())
    return render_template("admin/users.html", rows=rows)


@app.post("/admin/users/<int:uid>/role")
@admin_required
def admin_user_role(uid):
    u = db.session.get(User, uid) or abort(404)
    if u.id == g.user.id:
        flash("You can't change your own role.", "error")
    elif u.is_admin and User.query.filter_by(is_admin=True).count() <= 1:
        flash("Keep at least one admin account.", "error")
    else:
        u.is_admin = not u.is_admin
        db.session.commit()
        invalidate_leaderboard_cache()
        flash("%s is now %s." % (u.username, "an admin" if u.is_admin else "a player"), "ok")
    return redirect(url_for("admin_users"))


@app.post("/admin/users/<int:uid>/team")
@admin_required
def admin_user_remove_team(uid):
    u = db.session.get(User, uid) or abort(404)
    if not u.team_id:
        flash("%s is not on a team." % u.username, "error")
    else:
        name = u.team.name
        remove_user_from_team(u)
        db.session.commit()
        invalidate_leaderboard_cache()
        flash("%s was removed from %s." % (u.username, name), "ok")
    return redirect(url_for("admin_users"))


@app.post("/admin/users/<int:uid>/delete")
@admin_required
def admin_user_delete(uid):
    u = db.session.get(User, uid) or abort(404)
    if u.id == g.user.id:
        flash("You can't delete your own account.", "error")
    elif u.is_admin and User.query.filter_by(is_admin=True).count() <= 1:
        flash("Keep at least one admin account.", "error")
    else:
        if u.team_id:
            remove_user_from_team(u)
        Sacrifice.query.filter_by(user_id=u.id).delete()
        Submission.query.filter_by(user_id=u.id).delete()
        Solve.query.filter_by(user_id=u.id).delete()
        NotificationRead.query.filter_by(user_id=u.id).delete()
        Notification.query.filter_by(created_by=u.id).update({Notification.created_by: None})
        if u.snap:
            db.session.delete(u.snap)
        db.session.delete(u)
        db.session.commit()
        invalidate_leaderboard_cache()
        flash("User deleted.", "ok")
    return redirect(url_for("admin_users"))


@app.post("/admin/mode")
@admin_required
def admin_mode():
    mode = request.form.get("mode", "")
    if mode not in ("user", "team"):
        abort(400)
    set_setting("platform_mode", mode)
    db.session.commit()
    flash("Platform switched to %s mode." % ("team" if mode == "team" else "user"), "ok")
    return redirect(url_for("admin_dashboard"))


# --------------------------------------------------------------------------
# Admin teams
# --------------------------------------------------------------------------
@app.get("/admin/teams")
@admin_required
def admin_teams():
    rows = (db.session.query(Team, func.count(User.id))
            .outerjoin(User, User.team_id == Team.id)
            .group_by(Team.id)
            .order_by(Team.name).all())
    scores = {team.id: team_score(team) for team, _ in rows}
    return render_template("admin/teams.html", rows=rows, scores=scores)


@app.post("/admin/teams/<int:tid>/delete")
@admin_required
def admin_team_delete(tid):
    team = db.session.get(Team, tid) or abort(404)
    name = team.name
    disband_team(team)
    db.session.commit()
    invalidate_leaderboard_cache()
    flash("%s was deleted. Its members can join another team." % name, "ok")
    return redirect(url_for("admin_teams"))


@app.post("/admin/teams/<int:tid>/members/<int:uid>/remove")
@admin_required
def admin_team_remove_member(tid, uid):
    team = db.session.get(Team, tid) or abort(404)
    member = db.session.get(User, uid) or abort(404)
    if member.team_id != team.id:
        abort(404)
    team_name = team.name
    username = member.username
    remove_user_from_team(member)
    db.session.commit()
    invalidate_leaderboard_cache()
    flash("%s was removed from %s." % (username, team_name), "ok")
    return redirect(url_for("admin_teams"))


# --------------------------------------------------------------------------
# Admin notifications
# --------------------------------------------------------------------------
@app.route("/admin/notifications", methods=["GET", "POST"])
@admin_required
def admin_notifications():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        message = request.form.get("message", "").strip()
        if not title or len(title) > 120:
            flash("Notification title is required (max 120 characters).", "error")
        elif not message or len(message) > 4000:
            flash("Notification message is required (max 4000 characters).", "error")
        else:
            db.session.add(Notification(title=title, message=message,
                                        created_by=g.user.id, active=True))
            db.session.commit()
            invalidate_leaderboard_cache()
            flash("Notification pushed to all players.", "ok")
            return redirect(url_for("admin_notifications"))
    items = Notification.query.order_by(Notification.created.desc()).all()
    read_counts = dict(db.session.query(NotificationRead.notification_id,
                                       func.count(NotificationRead.id))
                       .group_by(NotificationRead.notification_id).all())
    return render_template("admin/notifications.html", items=items,
                           read_counts=read_counts)


@app.post("/admin/notifications/<int:nid>/toggle")
@admin_required
def admin_notification_toggle(nid):
    item = db.session.get(Notification, nid) or abort(404)
    item.active = not item.active
    db.session.commit()
    flash("Notification is now %s." % ("active" if item.active else "inactive"), "ok")
    return redirect(url_for("admin_notifications"))


@app.post("/admin/notifications/<int:nid>/delete")
@admin_required
def admin_notification_delete(nid):
    item = db.session.get(Notification, nid) or abort(404)
    NotificationRead.query.filter_by(notification_id=item.id).delete()
    db.session.delete(item)
    db.session.commit()
    flash("Notification deleted.", "ok")
    return redirect(url_for("admin_notifications"))


# --------------------------------------------------------------------------
# Admin submissions audit stream & brute-force detection
# --------------------------------------------------------------------------
@app.route("/admin/submissions")
@admin_required
def admin_submissions():
    status_filter = (request.args.get("status") or "").strip()
    challenge_filter = request.args.get("challenge_id", type=int)
    user_filter = request.args.get("user_id", type=int)
    search_query = (request.args.get("q") or "").strip()

    query = Submission.query.join(User).join(Challenge)
    if status_filter in ("correct", "wrong", "already_solved"):
        query = query.filter(Submission.status == status_filter)
    if challenge_filter:
        query = query.filter(Submission.challenge_id == challenge_filter)
    if user_filter:
        query = query.filter(Submission.user_id == user_filter)
    if search_query:
        query = query.filter(or_(
            User.username.ilike(f"%{search_query}%"),
            Submission.ip_address.ilike(f"%{search_query}%"),
            Submission.provided_flag.ilike(f"%{search_query}%"),
            Challenge.title.ilike(f"%{search_query}%")
        ))

    submissions = query.order_by(Submission.created.desc()).limit(150).all()

    # Brute-force & anomaly heuristics (more than 8 wrong attempts in past 15 min)
    fifteen_mins_ago = now() - timedelta(minutes=15)
    flag_spammers = (db.session.query(Submission.ip_address, User.username, func.count(Submission.id))
                     .join(User, User.id == Submission.user_id)
                     .filter(Submission.status == "wrong", Submission.created >= fifteen_mins_ago)
                     .group_by(Submission.ip_address, User.username)
                     .having(func.count(Submission.id) >= 8)
                     .all())

    stats = dict(
        total=Submission.query.count(),
        correct=Submission.query.filter_by(status="correct").count(),
        wrong=Submission.query.filter_by(status="wrong").count(),
        already=Submission.query.filter_by(status="already_solved").count(),
        unique_ips=db.session.query(func.count(func.distinct(Submission.ip_address))).scalar() or 0
    )
    all_challenges = Challenge.query.order_by(Challenge.title).all()

    return render_template("admin/submissions.html",
                           submissions=submissions,
                           stats=stats,
                           spammers=flag_spammers,
                           challenges=all_challenges,
                           current_status=status_filter,
                           current_cid=challenge_filter,
                           search_query=search_query)


@app.get("/admin/api/submissions/stream")
@admin_required
def admin_api_submissions_stream():
    after_id = request.args.get("after_id", type=int, default=0)
    new_subs = (Submission.query
                .filter(Submission.id > after_id)
                .order_by(Submission.id.desc())
                .limit(50).all())

    data = [{
        "id": s.id,
        "username": s.user.username if s.user else "Unknown",
        "team": s.team.name if s.team else (s.user.team.name if s.user and s.user.team else "—"),
        "challenge": s.challenge.title if s.challenge else "—",
        "category": s.challenge.category if s.challenge else "—",
        "flag": s.provided_flag,
        "status": s.status,
        "ip": s.ip_address or "127.0.0.1",
        "time": s.created.strftime("%H:%M:%S UTC") if s.created else ""
    } for s in new_subs]
    return jsonify(submissions=data)


@app.get("/admin/export/submissions.csv")
@admin_required
def admin_export_submissions():
    rows = (db.session.query(Submission, User, Challenge)
            .join(User, User.id == Submission.user_id)
            .outerjoin(Challenge, Challenge.id == Submission.challenge_id)
            .order_by(Submission.created.desc()).all())
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "created_utc", "username", "team", "challenge", "category", "status", "provided_flag", "ip_address"])
    for sub, user, ch in rows:
        writer.writerow([
            sub.id,
            sub.created.strftime("%Y-%m-%d %H:%M:%S") if sub.created else "",
            user.username,
            user.team.name if user.team else "",
            ch.title if ch else "[Deleted Challenge]",
            ch.category if ch else "[N/A]",
            sub.status,
            sub.provided_flag,
            sub.ip_address or ""
        ])
    return Response(buf.getvalue(), mimetype="text/csv", headers={
        "Content-Disposition": "attachment; filename=ctf-submissions-audit.csv"
    })


# --------------------------------------------------------------------------
# Admin exports
# --------------------------------------------------------------------------
@app.get("/admin/export/solves.csv")
@admin_required
def admin_export_solves():
    rows = (db.session.query(Solve, User, Challenge)
            .join(User, User.id == Solve.user_id)
            .join(Challenge, Challenge.id == Solve.challenge_id)
            .order_by(Solve.solved_at).all())
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["solved_at_utc", "username", "team", "challenge",
                     "category", "points", "admin_solve"])
    for solve, user, challenge in rows:
        writer.writerow([
            solve.solved_at.strftime("%Y-%m-%d %H:%M:%S") if solve.solved_at else "",
            user.username,
            user.team.name if user.team else "",
            challenge.title,
            challenge.category,
            challenge.points,
            "yes" if user.is_admin else "no",
        ])
    return Response(buf.getvalue(), mimetype="text/csv", headers={
        "Content-Disposition": "attachment; filename=ctf-solves.csv"})


@app.get("/admin/export/users.csv")
@admin_required
def admin_export_users():
    rows = User.query.order_by(User.created).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["username", "email", "role", "team", "created_utc"])
    for user in rows:
        writer.writerow([
            user.username,
            user.email,
            "admin" if user.is_admin else "player",
            user.team.name if user.team else "",
            user.created.strftime("%Y-%m-%d %H:%M:%S") if user.created else "",
        ])
    return Response(buf.getvalue(), mimetype="text/csv", headers={
        "Content-Disposition": "attachment; filename=ctf-users.csv"})


def sniff_image(head):
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head[:3] == b"\xff\xd8\xff":
        return "jpg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None


def remove_custom_bg():
    old = get_setting("bg_image")
    if old:
        path = os.path.join(UPLOAD_DIR, os.path.basename(old))
        if os.path.exists(path):
            os.remove(path)
    set_setting("bg_image", "")


@app.route("/admin/settings", methods=["GET", "POST"])
@admin_required
def admin_settings():
    if request.method == "POST":
        name = request.form.get("platform_name", "").strip()
        tagline = request.form.get("tagline", "").strip()
        if not name or len(name) > 40 or len(tagline) > 140:
            flash("Name is required (max 40). Tagline max 140 characters.", "error")
            return redirect(url_for("admin_settings"))
        set_setting("platform_name", name)
        set_setting("tagline", tagline)
        set_setting("registration_open", "1" if request.form.get("registration_open") == "1" else "0")
        set_setting("scoreboard_visible", "1" if request.form.get("scoreboard_visible") == "1" else "0")
        mode = request.form.get("platform_mode", "user")
        set_setting("platform_mode", mode if mode in ("user", "team") else "user")
        theme = request.form.get("accent_theme", "arena")
        set_setting("accent_theme", theme if theme in THEMES else "arena")

        ev_start = request.form.get("event_start", "").strip()
        ev_end = request.form.get("event_end", "").strip()
        if ev_start:
            set_setting("event_start", ev_start)
        if ev_end:
            set_setting("event_end", ev_end)
        was_frozen = (get_setting("event_frozen") == "1")
        now_frozen = (request.form.get("event_frozen") == "1")
        set_setting("event_frozen", "1" if now_frozen else "0")
        if now_frozen and not was_frozen:
            set_setting("event_freeze_time", now().isoformat())
        elif not now_frozen:
            set_setting("event_freeze_time", "")

        # Save Sector / Stone release and visibility states
        for s in STONES:
            k = s["key"]
            state_val = request.form.get("sector_%s_state" % k, "live")
            release_val = request.form.get("sector_%s_release" % k, "").strip()
            set_setting("sector_%s_state" % k, state_val if state_val in ("live", "scheduled", "locked") else "live")
            set_setting("sector_%s_release" % k, release_val)

        # Minimum required solves per stone (global fallback + per-stone)
        try:
            req_solves = int(request.form.get("stone_solves_required", 3))
            req_solves = max(1, min(20, req_solves))
        except (ValueError, TypeError):
            req_solves = 3
        set_setting("stone_solves_required", str(req_solves))
        set_setting("stone_required", str(req_solves))

        for s in STONES:
            k = s["key"]
            val = request.form.get(f"stone_{k}_required")
            if val is not None and str(val).strip() != "":
                try:
                    s_req = max(1, min(50, int(val)))
                    set_setting(f"stone_{k}_required", str(s_req))
                except (ValueError, TypeError):
                    pass

        upload = request.files.get("bg_file")
        if request.form.get("reset_bg") == "1":
            remove_custom_bg()
        elif upload and upload.filename:
            data = upload.read()
            if len(data) > MAX_BG_BYTES:
                flash("Background must be 6 MB or smaller.", "error")
                db.session.rollback()
                return redirect(url_for("admin_settings"))
            ext = sniff_image(data[:16])
            if not ext:
                flash("Background must be a PNG, JPG or WebP image.", "error")
                db.session.rollback()
                return redirect(url_for("admin_settings"))
            remove_custom_bg()
            fname = "bg_%s.%s" % (secrets.token_hex(6), ext)
            with open(os.path.join(UPLOAD_DIR, fname), "wb") as f:
                f.write(data)
            set_setting("bg_image", fname)
        db.session.commit()
        invalidate_leaderboard_cache()
        flash("Settings saved.", "ok")
        return redirect(url_for("admin_settings"))
    sector_matrix = []
    for s in STONES:
        k = s["key"]
        s_state, s_dt = get_sector_state(k)
        sector_matrix.append(dict(
            key=k,
            name=s["name"],
            cat=s["cat"],
            color=s["color"],
            required=get_stone_required(k),
            state=get_setting("sector_%s_state" % k) or "live",
            release=get_setting("sector_%s_release" % k) or "",
            release_dt=s_dt
        ))

    return render_template("admin/settings.html",
                           has_custom_bg=bool(get_setting("bg_image")),
                           themes=THEMES,
                           accent_theme=get_theme(),
                           event_start=get_setting("event_start"),
                           event_end=get_setting("event_end"),
                           event_frozen=get_setting("event_frozen") == "1",
                           stone_solves_required=get_stone_solves_required(),
                           sector_matrix=sector_matrix)


# --------------------------------------------------------------------------
# Stone Hunt seed content
# --------------------------------------------------------------------------
# (category, title, points, description, hint, flag)
SEED_CHALLENGES = [
    ("Power Stone", "Load the Core", 200,
     "The service validates that user input is positive, but an arithmetic boundary in 32-bit signed integer space allows wrapping around INT_MAX. Compute the integer overflow payload to bypass the check.",
     "Check the signed integer range limit (2,147,483,647). An addition past this value rolls over into negative signed territory.", "flag{power_load_the_core}"),
    ("Power Stone", "Overcharge", 300,
     "By overflowing the input stack buffer, overwrite the saved return address (EIP/RIP) and hijack execution to the target routine.",
     "Calculate the exact padding needed to overwrite the saved instruction pointer using standard cyclic pattern generation.", "flag{power_overcharge}"),

    ("Space Stone", "Portal Coordinates", 200,
     "A BGP network routing capture records Autonomous System hops. Reconstruct the Autonomous System traversal path in chronological order to derive the flag.",
     "Sort the packet captures by packet arrival timestamp and follow the BGP AS-Path attributes.", "flag{space_portal_coordinates}"),
    ("Space Stone", "Jump Point", 300,
     "A firewall opens only when a secret port knocking sequence is sent across closed UDP ports. Extract the exact sequence of knocked ports from the traffic log to reveal the flag.",
     "Inspect firewall drop logs for sequential connection attempts to three distinct ports from the same source IP.", "flag{space_jump_point}"),

    ("Reality Stone", "Wrong Reflection", 200,
     "An administrative gateway reflects user feedback directly into the rendered response without contextual encoding. Construct an injection payload that executes within the DOM to extract the administrative session token.",
     "Inspect the surrounding HTML tags. Break out of the attribute boundary using unescaped quotes.", "flag{reality_wrong_reflection}"),
    ("Reality Stone", "Shape Shifter", 300,
     "The authentication proxy verifies client tokens using JSON Web Signatures (JWS). Exploit an algorithm confusion flaw between asymmetric RS256 and symmetric HS256 to forge a valid administrator token using the server's public key.",
     "Switch the 'alg' header in the JWT from RS256 to HS256, then sign the token using the server's public verification certificate as the HMAC secret key.", "flag{reality_shape_shifter}"),

    ("Soul Stone", "Ransomware Workstation", 500,
     "Infected workstation with active ransomware (.OVA). The victim filesystem is encrypted. Reverse the ransomware decryptor or analyze memory dumps to recover the master flag.",
     "Analyze the ransomware binary in the user home directory or memory dump to locate the decryption key and recover the flag.", "flag{soul_price_of_admission}"),

    ("Mind Stone", "Logic Loop", 200,
     "A proprietary stream cipher generates one-time pads using an insecure Linear Congruential Generator (LCG). Given three consecutive pseudo-random states, solve for the linear recurrence constants and predict the decryption keystream.",
     "LCG state formulas: X_{n+1} = (a * X_n + c) mod m. Given three states, 'a' and 'c' can be computed using modular arithmetic.", "flag{mind_logic_loop}"),
    ("Mind Stone", "Purple Puzzle", 300,
     "An encrypted transmission uses RSA encryption with a disproportionately small private exponent (d < N^0.29). Apply Wiener's continued fractions attack to factor the public modulus N and recover the private key.",
     "Wiener's theorem shows that k/d is among the continued fraction convergents of e/N. Iterate through convergents to find 'd'.", "flag{mind_purple_puzzle}"),

    ("Time Stone", "Loop de Loop", 200,
     "A Linux server was compromised via brute-force authentication. Correlate timestamps between auth.log, wtmp, and systemd journal events to pinpoint the exact millisecond the adversary established their persistent shell.",
     "Look for the successful 'Accepted password' or 'Accepted publickey' event that immediately followed failed attempts in /var/log/auth.log.", "flag{time_loop_de_loop}"),
    ("Time Stone", "Rewind", 300,
     "An intrusion payload altered its own file modification timestamps ($STANDARD_INFORMATION) to match system libraries in System32. Perform timeline analysis on the NTFS $MFT record to reveal the true $FILE_NAME creation timestamp.",
     "In NTFS forensics, timestomping typically only modifies $STANDARD_INFORMATION; the $FILE_NAME attribute inside the MFT record remains unchanged.", "flag{time_rewind}"),
    ("Time Stone", "Temporal Buffer", 400,
     "A memory dump from an active web server reveals code injection inside a worker process. Analyze the process heap and identify unmapped executable pages to extract the in-memory payload string.",
     "Use Volatility with the malfind plugin to locate memory segments marked PAGE_EXECUTE_READWRITE without a backing file on disk.", "flag{time_temporal_buffer}"),
]

# Original challenges are folded into stones so their solves keep counting.
SEED_LEGACY = {"Reactor Passphrase Audit": "Power Stone", "weee": "Power Stone",
               "Subspace Beacon Frame": "Space Stone", "main": "Space Stone",
               "Corporate Footprint": "Reality Stone", "eves me": "Reality Stone",
               "Spooky Cryptic Binary": "Mind Stone", "nihal;": "Mind Stone"}
SEED_PER_STONE = 3


def seed_stone_challenges():
    """Give every stone at least three targets. Idempotent; never touches solves."""
    if get_setting("demo_challenges_seeded") == "1":
        return
    if Challenge.query.filter(Challenge.category.in_(STONE_CATS)).count():
        set_setting("demo_challenges_seeded", "1")
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
        return
    if os.environ.get("DISABLE_DEMO_CHALLENGES", "0") == "1":
        return
    for title, cat in SEED_LEGACY.items():
        ch = Challenge.query.filter_by(title=title).first()
        if ch and ch.category not in STONE_BY_CAT:
            ch.category = cat
    added = 0
    for cat, title, points, desc, hint, flag in SEED_CHALLENGES:
        if Challenge.query.filter_by(title=title).first():
            continue
        max_for_cat = 1 if cat == "Soul Stone" else SEED_PER_STONE
        if Challenge.query.filter_by(category=cat).count() >= max_for_cat:
            continue
        db.session.add(Challenge(title=title, category=cat, description=desc,
                                 hints=hint, points=points, flag=flag,
                                 visible=True))
        added += 1
    set_setting("demo_challenges_seeded", "1")
    db.session.commit()
    if added:
        print("\n  Stone Hunt seeded: %d sample challenge(s)" % added)
        print("  6 stone categories x %d+ challenges ready\n" % SEED_PER_STONE)


# --------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------
@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(413)
def http_error(e):
    msgs = {403: "You don't have access to this page.",
            404: "That page doesn't exist.",
            413: "That upload is too large. Challenge files can be up to 25 MB."}
    msg = msgs.get(e.code) or getattr(e, "description", "Bad request.")
    return render_template("error.html", code=e.code, message=msg), e.code


@app.errorhandler(500)
def internal_server_error(e):
    try:
        db.session.rollback()
    except Exception:
        pass
    return render_template("error.html", code=500, message="An internal server error occurred. Please contact the administrator."), 500


# --------------------------------------------------------------------------
# Bootstrap
# --------------------------------------------------------------------------
def ensure_schema():
    """Add tables and columns introduced after the first release (SQLite-friendly)."""
    insp = sa_inspect(db.engine)
    tables = insp.get_table_names()
    changed = False

    if "challenge" in tables:
        cols = {c["name"] for c in insp.get_columns("challenge")}
        additions = {
            "hints": "TEXT",
            "file_name": "VARCHAR(255)",
            "file_original": "VARCHAR(160)",
            "file_size": "INTEGER",
            "start_at": "DATETIME",
            "end_at": "DATETIME",
        }
        for name, ddl in additions.items():
            if name not in cols:
                db.session.execute(text("ALTER TABLE challenge ADD COLUMN %s %s" % (name, ddl)))
                changed = True

    if "user" in tables:
        user_cols = {c["name"] for c in insp.get_columns("user")}
        if "team_id" not in user_cols:
            db.session.execute(text("ALTER TABLE user ADD COLUMN team_id INTEGER"))
            changed = True

    if changed:
        db.session.commit()
        invalidate_leaderboard_cache()

    if "snap" not in tables:
        Snap.__table__.create(bind=db.engine, checkfirst=True)
    if "submission" not in tables:
        Submission.__table__.create(bind=db.engine, checkfirst=True)
    if "sacrifice" not in tables:
        Sacrifice.__table__.create(bind=db.engine, checkfirst=True)

    # High-concurrency performance indexes
    indexes = [
        "CREATE INDEX IF NOT EXISTS ix_submission_user_chal ON submission(user_id, challenge_id)",
        "CREATE INDEX IF NOT EXISTS ix_submission_team_chal ON submission(team_id, challenge_id)",
        "CREATE INDEX IF NOT EXISTS ix_solve_chal_id ON solve(challenge_id)",
        "CREATE INDEX IF NOT EXISTS ix_solve_user_id ON solve(user_id)",
        "CREATE INDEX IF NOT EXISTS ix_sacrifice_user_active ON sacrifice(user_id, active)",
        "CREATE INDEX IF NOT EXISTS ix_challenge_vis_cat ON challenge(visible, category)",
    ]
    for idx_sql in indexes:
        try:
            db.session.execute(text(idx_sql))
        except Exception:
            pass
    db.session.commit()


def bootstrap():
    # Includes Snap on both new installations and existing databases.
    db.create_all()
    ensure_schema()
    seed_stone_challenges()

    # Preload settings cache into memory
    with _SETTINGS_CACHE_LOCK:
        for s in Setting.query.all():
            _SETTINGS_CACHE[s.key] = s.value
    if not User.query.filter_by(is_admin=True).first():
        username = os.environ.get("ADMIN_USER", "admin")
        password = os.environ.get("ADMIN_PASS") or secrets.token_urlsafe(12)
        email = os.environ.get("ADMIN_EMAIL", "admin@localhost.local")
        user = User.query.filter(func.lower(User.username) == username.lower()).first()
        if not user:
            user = User(username=username, email=email,
                        password_hash=generate_password_hash(password))
            db.session.add(user)
        user.is_admin = True
        db.session.commit()
        invalidate_leaderboard_cache()
        print("\n  First run: admin account created")
        print("  username: %s\n  password: %s\n  (change ADMIN_USER / ADMIN_PASS env vars to choose your own)\n"
              % (username, password))


with app.app_context():
    bootstrap()

if __name__ == "__main__":
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", 4002))
    use_waitress = os.environ.get("USE_WAITRESS", "1") == "1"

    if use_waitress:
        try:
            from waitress import serve
            threads = int(os.environ.get("WAITRESS_THREADS", 32))
            print("\n" + "=" * 62)
            print("  AVENGERS // LOST HALF HIGH-CONCURRENCY WSGI ENGINE")
            print(f"  Listening on: http://{host}:{port}  (Threads: {threads})")
            print("  Engine: Waitress Production Multi-Threaded WSGI")
            print("  Optimized for 100+ concurrent players (Zero Blocking)")
            print("=" * 62 + "\n")
            serve(app, host=host, port=port, threads=threads, connection_limit=250, channel_timeout=30)
        except ImportError:
            app.run(host=host, port=port, debug=False, threaded=True)
    else:
        app.run(host=host, port=port, debug=False, threaded=True)

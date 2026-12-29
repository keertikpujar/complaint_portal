"""
Digital Complaint Portal for Gram Panchayats (Team 31)

Python + Flask, HTML/CSS/JavaScript, SQLite + Flask-SQLAlchemy.

Who uses it
  citizen      belongs to one Gram Panchayat (chosen State > District > Taluk > Gram Panchayat)
  staff        works for one Gram Panchayat
  admin        runs one Gram Panchayat: sees only its complaints, assigns staff, makes reports
  superadmin   oversees every Panchayat and creates the Panchayat admins

Workflow
  Citizen submits complaint (with a map location) -> admin of that Gram Panchayat assigns staff
  -> staff updates the status -> citizen tracks it and gets notifications.
"""
import csv
import io
import json
import math
import os
import re
import secrets
import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from functools import wraps
from urllib.parse import urlsplit

from flask import (Flask, Response, abort, flash, g, jsonify, make_response, redirect,
                   render_template, request, session, url_for)
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import or_
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.serving import WSGIRequestHandler

import directory
import geo_match
import i18n
from i18n import _

# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-secret-key-before-deploying")
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get(
    "DATABASE_URL", "sqlite:///" + os.path.join(BASE_DIR, "portal.db"))
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024          # photos up to 2 MB
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

db = SQLAlchemy(app)

CATEGORIES = ["Water Supply", "Sanitation & Garbage", "Drainage", "Street Light", "Roads", "Other"]
STATUSES = ["Submitted", "Assigned", "In Progress", "Resolved", "Rejected"]
STAFF_STATUSES = ["In Progress", "Resolved", "Rejected"]    # what staff can set
ROLE_NAMES = {"citizen": "Citizen", "staff": "Staff", "admin": "Panchayat Admin", "superadmin": "Super Admin"}
WARDS = [str(i) for i in range(1, 41)]                      # Ward 1 .. 40
ALLOWED_IMAGES = {"png", "jpg", "jpeg"}
OVERDUE_DAYS = 3                                            # pending longer than this = overdue
NAME_MAX_LEN = 80
PASSWORD_MIN_LEN = 6
PASSWORD_MAX_LEN = 128
MAX_REF_LEN = 40
LOGIN_MAX_ATTEMPTS = 5                                      # wrong passwords per phone before lockout
LOGIN_IP_MAX_ATTEMPTS = 30                                  # wrong passwords per IP before lockout
LOGIN_WINDOW_MINUTES = 15
LOGIN_LOCK_MINUTES = 15
INDIA_LAT = (6.0, 37.6)                                     # a map pin must fall inside India
INDIA_LNG = (68.0, 97.5)
STATUS_COLORS = {"Submitted": "#3b7dd8", "Assigned": "#7a4fb5", "In Progress": "#e0a526",
                 "Resolved": "#2f9e62", "Rejected": "#c9503c"}


def load_maps_key():
    """Google Maps API key: environment variable GOOGLE_MAPS_API_KEY, or the file maps_key.txt."""
    key = os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()
    if not key:
        path = os.path.join(BASE_DIR, "maps_key.txt")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                key = f.read().strip()
    return key if re.fullmatch(r"[A-Za-z0-9_\-]{20,100}", key) else ""


MAPS_KEY = load_maps_key()


# --------------------------------------------------------------------------
# Database models (tables)
# --------------------------------------------------------------------------
class Panchayat(db.Model):
    """A Gram Panchayat that someone has chosen. Copied from data/directory.db when first used."""
    id = db.Column(db.Integer, primary_key=True, autoincrement=False)    # official LGD code
    name = db.Column(db.String(120), nullable=False)
    block_code = db.Column(db.Integer)
    block_name = db.Column(db.String(120))
    district_code = db.Column(db.Integer, nullable=False)
    district_name = db.Column(db.String(120), nullable=False)
    state_code = db.Column(db.Integer, nullable=False)
    state_name = db.Column(db.String(120), nullable=False)

    @property
    def label(self):
        parts = [self.name, self.block_name, self.district_name, self.state_name]
        return ", ".join(p for p in parts if p)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    phone = db.Column(db.String(10), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(10), nullable=False, default="citizen")  # citizen/staff/admin/superadmin
    ward = db.Column(db.String(5))
    panchayat_id = db.Column(db.Integer, db.ForeignKey("panchayat.id"))
    must_change_password = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, default=datetime.now)
    panchayat = db.relationship("Panchayat")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)   # never store plain text

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Complaint(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    ref = db.Column(db.String(20), unique=True)                 # unique complaint ID, e.g. GP-2026-00007
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    panchayat_id = db.Column(db.Integer, db.ForeignKey("panchayat.id"))
    category = db.Column(db.String(30), nullable=False)
    description = db.Column(db.Text, nullable=False)
    ward = db.Column(db.String(5), nullable=False)
    location = db.Column(db.String(120))                        # landmark typed by the citizen
    latitude = db.Column(db.Float)                              # map pin
    longitude = db.Column(db.Float)
    image = db.Column(db.String(120))
    status = db.Column(db.String(20), nullable=False, default="Submitted")
    assigned_to = db.Column(db.Integer, db.ForeignKey("user.id"))
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now)
    resolved_at = db.Column(db.DateTime)

    user = db.relationship("User", foreign_keys=[user_id], backref="complaints")
    staff = db.relationship("User", foreign_keys=[assigned_to])
    panchayat = db.relationship("Panchayat")
    updates = db.relationship("ComplaintUpdate", backref="complaint",
                              order_by="ComplaintUpdate.id", cascade="all, delete-orphan")
    supports = db.relationship("Support", backref="complaint", cascade="all, delete-orphan")

    @property
    def is_open(self):
        return self.status not in ("Resolved", "Rejected")

    @property
    def is_overdue(self):
        return self.is_open and self.created_at < datetime.now() - timedelta(days=OVERDUE_DAYS)

    @property
    def reporters(self):
        """How many citizens reported this problem: the one who filed it + everyone who joined."""
        return 1 + len(self.supports)

    @property
    def has_pin(self):
        return self.latitude is not None and self.longitude is not None


class ComplaintUpdate(db.Model):
    """History of every status change (shown as a timeline)."""
    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaint.id"), nullable=False)
    status = db.Column(db.String(20), nullable=False)
    remark = db.Column(db.String(300))
    by_user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    created_at = db.Column(db.DateTime, default=datetime.now)
    by = db.relationship("User")


class Support(db.Model):
    """A citizen who pressed 'Same problem, add me' on someone else's complaint."""
    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaint.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now)
    user = db.relationship("User")
    __table_args__ = (db.UniqueConstraint("complaint_id", "user_id", name="one_support_per_user"),)


class PasswordRequest(db.Model):
    """'I forgot my password' request, handled by the Panchayat admin."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    note = db.Column(db.String(100))
    status = db.Column(db.String(12), nullable=False, default="Pending")   # Pending / Done / Dismissed
    created_at = db.Column(db.DateTime, default=datetime.now)
    handled_at = db.Column(db.DateTime)
    user = db.relationship("User")


class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaint.id"))
    message = db.Column(db.String(300), nullable=False)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.now)
    complaint = db.relationship("Complaint")


class UserSession(db.Model):
    """Server-side session tokens so logging out immediately invalidates the old cookie."""
    id = db.Column(db.String(64), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.now)


class LoginAttempt(db.Model):
    """Tracks failed login attempts per phone number and IP address."""
    key = db.Column(db.String(100), primary_key=True)
    count = db.Column(db.Integer, nullable=False, default=0)
    window_start = db.Column(db.DateTime, nullable=False, default=datetime.now)
    locked_until = db.Column(db.DateTime)


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
def add_update(complaint, status, remark, user):
    db.session.add(ComplaintUpdate(complaint_id=complaint.id, status=status,
                                   remark=remark, by_user_id=user.id if user else None))


def notify(user_id, message, complaint=None):
    db.session.add(Notification(user_id=user_id, message=message,
                                complaint_id=complaint.id if complaint else None))


def parse_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def phone_ok(phone):
    return bool(re.fullmatch(r"[6-9]\d{9}", phone or ""))


def name_error(name, empty_msg):
    """Validate a person's name, giving a clear message when it is too long."""
    if len(name) < 2:
        return _(empty_msg)
    if len(name) > NAME_MAX_LEN:
        return _("Name is too long (max {n} characters).", n=NAME_MAX_LEN)
    return None


def password_error(password, new=False):
    """Reject empty, whitespace-only, too-short, or too-long passwords."""
    if not password or not password.strip():
        return _("New password cannot be blank or only spaces." if new else "Password cannot be blank or only spaces.")
    if len(password.strip()) < PASSWORD_MIN_LEN:
        return _("New password must be at least {n} characters." if new else "Password must be at least {n} characters.", n=PASSWORD_MIN_LEN)
    if len(password) > PASSWORD_MAX_LEN:
        return _("New password is too long (max {n} characters)." if new else "Password is too long (max {n} characters).", n=PASSWORD_MAX_LEN)
    return None


def create_session(user):
    """Create a server-side session token and bind it to the browser cookie."""
    sid = secrets.token_urlsafe(32)
    db.session.add(UserSession(id=sid, user_id=user.id))
    db.session.commit()
    session.clear()
    session["user_id"] = user.id
    session["sid"] = sid


def revoke_session():
    """Delete the current server-side session token so the old cookie stops working."""
    sid = session.get("sid")
    if sid:
        row = db.session.get(UserSession, sid)
        if row:
            db.session.delete(row)
            db.session.commit()


def revoke_all_user_sessions(user_id, keep_sid=None):
    """Revoke all server-side sessions for a user (optionally keeping the current one)."""
    query = UserSession.query.filter_by(user_id=user_id)
    if keep_sid:
        query = query.filter(UserSession.id != keep_sid)
    query.delete(synchronize_session=False)


def _login_limits(phone, ip):
    limits = []
    if phone:
        limits.append((f"phone:{phone[:40]}", LOGIN_MAX_ATTEMPTS))
    if ip:
        limits.append((f"ip:{ip[:60]}", LOGIN_IP_MAX_ATTEMPTS))
    return limits


def login_locked_seconds(phone, ip):
    """Seconds remaining on any active login lockout for this phone number or IP."""
    now = datetime.now()
    remaining = 0
    for key, _limit in _login_limits(phone, ip):
        row = db.session.get(LoginAttempt, key)
        if row and row.locked_until and row.locked_until > now:
            remaining = max(remaining, int(math.ceil((row.locked_until - now).total_seconds())))
    return remaining


def record_failed_login(phone, ip):
    """Record a failed login attempt and lock out the phone/IP after too many failures."""
    now = datetime.now()
    window = timedelta(minutes=LOGIN_WINDOW_MINUTES)
    for key, limit in _login_limits(phone, ip):
        row = db.session.get(LoginAttempt, key)
        if not row:
            row = LoginAttempt(key=key, count=1, window_start=now)
            db.session.add(row)
        elif now - row.window_start > window or (row.locked_until and row.locked_until <= now):
            row.count = 1
            row.window_start = now
            row.locked_until = None
        else:
            row.count += 1
        if row.count >= limit:
            row.locked_until = now + timedelta(minutes=LOGIN_LOCK_MINUTES)
    db.session.commit()


def clear_login_attempts(phone):
    """Clear the failed-attempt counter for a phone number after login or password reset."""
    if not phone:
        return
    row = db.session.get(LoginAttempt, f"phone:{phone[:40]}")
    if row:
        db.session.delete(row)
        db.session.commit()


def home_for(user):
    return url_for({"superadmin": "admin_dashboard", "admin": "admin_dashboard",
                    "staff": "staff_dashboard"}.get(user.role, "my_complaints"))


def is_admin(user):
    return user.role in ("admin", "superadmin")


def ensure_panchayat(code):
    """Return the Panchayat row for an official LGD code, creating it from the directory on first use."""
    code = parse_int(code)
    if not code:
        return None
    found = db.session.get(Panchayat, code)
    if found:
        return found
    try:
        chain = directory.gp_chain(code)
    except directory.DirectoryMissing:
        return None
    if not chain:
        return None
    found = Panchayat(id=chain["code"], name=chain["name"], block_code=chain["block_code"],
                      block_name=chain["block_name"], district_code=chain["district_code"],
                      district_name=chain["district_name"], state_code=chain["state_code"],
                      state_name=chain["state_name"])
    db.session.add(found)
    db.session.flush()
    return found


def picker_init(code):
    """Values the State > District > Taluk > Gram Panchayat picker should start with."""
    code = parse_int(code)
    try:
        chain = directory.gp_chain(code) if code else None
    except directory.DirectoryMissing:
        chain = None
    if not chain:
        return {}
    return {"state": chain["state_code"], "district": chain["district_code"],
            "block": chain["block_code"] or 0, "gp": chain["code"]}


def parse_coords(lat_text, lng_text):
    """(latitude, longitude, error). Both empty is fine (no pin)."""
    lat_text, lng_text = (lat_text or "").strip(), (lng_text or "").strip()
    if not lat_text and not lng_text:
        return None, None, None
    try:
        lat, lng = float(lat_text), float(lng_text)
    except ValueError:
        return None, None, _("The map location is not valid.")
    if not (INDIA_LAT[0] <= lat <= INDIA_LAT[1] and INDIA_LNG[0] <= lng <= INDIA_LNG[1]) \
            or math.isnan(lat) or math.isnan(lng):
        return None, None, _("The map location must be inside India.")
    return round(lat, 6), round(lng, 6), None


def login_required(*roles):
    """Block anonymous users, and users whose role is not in `roles`."""
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if not g.user:
                flash(_("Please log in to continue."), "error")
                return redirect(url_for("login"))
            if roles and g.user.role not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapper
    return decorator


def is_supporter(c, user_id):
    return any(s.user_id == user_id for s in c.supports)


def watcher_ids(c):
    """Citizens who should hear about this complaint: the one who filed it + everyone who joined."""
    return {c.user_id} | {s.user_id for s in c.supports}


def manages(c):
    """True if the logged-in user administers the Panchayat this complaint belongs to."""
    return g.user.role == "superadmin" or (g.user.role == "admin" and c.panchayat_id == g.user.panchayat_id)


def safe_next_url(target):
    """Allow only safe internal relative redirect paths (never another host or scheme)."""
    if not target or not isinstance(target, str):
        return None
    if len(target) > 500 or not target.startswith("/") or target.startswith("//"):
        return None
    if "\\" in target or "\r" in target or "\n" in target:
        return None
    parts = urlsplit(target)
    if parts.scheme or parts.netloc:
        return None
    return target


def can_view(c):
    return (manages(c) or c.user_id == g.user.id or c.assigned_to == g.user.id
            or (c.panchayat_id is not None and c.panchayat_id == g.user.panchayat_id
                and is_supporter(c, g.user.id)))


def can_track(c):
    """Super admin can track all complaints; everyone else only complaints of their own Gram Panchayat."""
    if g.user.role == "superadmin":
        return True
    return (g.user.panchayat_id is not None and c.panchayat_id is not None
            and c.panchayat_id == g.user.panchayat_id)


def can_update(c):
    return manages(c) or (g.user.role == "staff" and c.assigned_to == g.user.id)


def admin_query():
    """Complaints an admin may see: their own Panchayat's (the super admin sees all)."""
    query = Complaint.query
    if g.user.role == "admin":
        query = query.filter(Complaint.panchayat_id == g.user.panchayat_id)
    return query


def staff_by_panchayat():
    """{panchayat id: [staff]} so each complaint can be assigned to staff of its own Panchayat."""
    result = defaultdict(list)
    query = User.query.filter_by(role="staff").order_by(User.name)
    if g.user.role == "admin":
        query = query.filter_by(panchayat_id=g.user.panchayat_id)
    for s in query:
        result[s.panchayat_id].append(s)
    return result


def save_image(file):
    """Validate and save an uploaded photo. Returns file name, or None."""
    if not file or not file.filename:
        return None
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_IMAGES:
        raise ValueError(_("Photo must be a PNG or JPG file."))
    name = uuid.uuid4().hex + "." + ext
    file.save(os.path.join(UPLOAD_FOLDER, name))
    return name


def days_between(start, end):
    return (end - start).total_seconds() / 86400


def avg(values):
    return round(sum(values) / len(values), 1) if values else None


def build_stats(complaints):
    """Numbers for the dashboards and the public transparency page."""
    by_status = {s: 0 for s in STATUSES}
    by_category = {c: 0 for c in CATEGORIES}
    by_ward = {}
    resolution_days = []
    for c in complaints:
        by_status[c.status] = by_status.get(c.status, 0) + 1
        by_category[c.category] = by_category.get(c.category, 0) + 1
        by_ward[c.ward] = by_ward.get(c.ward, 0) + 1
        if c.resolved_at:
            resolution_days.append(days_between(c.created_at, c.resolved_at))
    open_list = [c for c in complaints if c.is_open]
    return {
        "total": len(complaints),
        "pending": len(open_list),
        "unassigned": sum(1 for c in open_list if c.assigned_to is None),
        "top_reported": sorted([c for c in open_list if c.reporters > 1],
                               key=lambda c: (-c.reporters, c.created_at))[:5],
        "overdue_list": sorted([c for c in open_list if c.is_overdue], key=lambda c: c.created_at),
        "resolved": by_status.get("Resolved", 0),
        "avg_days": avg(resolution_days),
        "by_status": by_status,
        "by_category": by_category,
        "by_ward": dict(sorted(by_ward.items(), key=lambda kv: int(kv[0]))),
    }


def chart_data(stats, third_title, third_labels, third_values):
    return {
        "status": {"labels": [_(k) for k in stats["by_status"]], "values": list(stats["by_status"].values())},
        "category": {"labels": [_(k) for k in stats["by_category"]], "values": list(stats["by_category"].values())},
        "third": {"title": third_title, "labels": third_labels, "values": third_values},
    }


def group_rows(complaints, key):
    """Counts per group (state, district, ward...) for the summary tables."""
    groups = defaultdict(list)
    for c in complaints:
        groups[key(c)].append(c)
    rows = []
    for label, items in groups.items():
        rows.append({"label": label, "received": len(items),
                     "resolved": sum(1 for c in items if c.status == "Resolved"),
                     "open": sum(1 for c in items if c.is_open),
                     "avg_days": avg([days_between(c.created_at, c.resolved_at) for c in items if c.resolved_at])})
    rows.sort(key=lambda r: (-r["received"], str(r["label"])))
    return rows


# --------------------------------------------------------------------------
# Security: current user, CSRF protection, template helpers, error pages
# --------------------------------------------------------------------------
@app.before_request
def load_user_and_check_csrf():
    g.lang = i18n.pick_language(request)
    g.user = None
    sid = session.get("sid")
    uid = session.get("user_id")
    if uid is not None or sid is not None:
        row = db.session.get(UserSession, sid) if sid else None
        user = db.session.get(User, uid) if (row and row.user_id == uid) else None
        if user:
            g.user = user
        else:
            session.clear()
    if request.method == "POST":
        token = request.form.get("csrf_token", "")
        if not token or not secrets.compare_digest(token, session.get("csrf_token", "")):
            abort(400)
    # after an admin reset the user must choose a new password before doing anything else
    if g.user and g.user.must_change_password and request.endpoint not in ("change_password", "logout", "static"):
        return redirect(url_for("change_password"))


def csrf_token():
    """Secret token placed in every form so other websites cannot submit it for you."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return session["csrf_token"]


def month_label(value):
    """'2026-11' -> 'November 2026'."""
    d = datetime.strptime(value, "%Y-%m")
    return i18n.month_name(d.month, i18n.current_lang()) + " " + str(d.year)


# a Jinja global is also visible inside the shared macros in _macros.html
app.jinja_env.globals.update(csrf_token=csrf_token, month_label=month_label, maps_key=MAPS_KEY,
                             status_colors=STATUS_COLORS, _=i18n._, tn=i18n.translate_message,
                             people=i18n.people)


@app.context_processor
def inject_globals():
    unread = 0
    pending_resets = 0
    if g.get("user"):
        unread = Notification.query.filter_by(user_id=g.user.id, is_read=False).count()
        if is_admin(g.user):
            pending_resets = len(pending_requests())
    lang = i18n.current_lang()
    return dict(unread_count=unread, pending_resets=pending_resets, STATUSES=STATUSES,
                CATEGORIES=CATEGORIES, WARDS=WARDS, ROLE_NAMES=ROLE_NAMES,
                lang=lang, LANGS=i18n.LANGS, js_strings=i18n.js_strings(lang))


@app.template_filter("dt")
def format_dt(value):
    if not value:
        return "-"
    return f"{value.day:02d} {i18n.month_name(value.month, i18n.current_lang(), short=True)} {value.year}, {value.strftime('%I:%M %p')}"


@app.route("/lang/<code>")
def set_language(code):
    """Language switch (English / Kannada / Hindi). Remembered in a cookie for a year; works without JavaScript."""
    target = request.args.get("next", "")
    # only go back to a page of this site (never to another website)
    if not target.startswith("/") or target.startswith("//") or "\\" in target:
        target = url_for("index")
    response = redirect(target)
    if code in i18n.LANGS:
        response.set_cookie(i18n.COOKIE, code, max_age=365 * 24 * 3600, samesite="Lax", httponly=True)
    return response


@app.errorhandler(400)
def bad_request(e):
    return render_template("error.html", code=400,
                           message=_("The form expired or was invalid. Please go back and try again.")), 400


@app.errorhandler(403)
def forbidden(e):
    return render_template("error.html", code=403,
                           message=_("You do not have permission to open this page.")), 403


@app.errorhandler(404)
def not_found(e):
    return render_template("error.html", code=404, message=_("Page not found.")), 404


@app.errorhandler(413)
def too_large(e):
    return render_template("error.html", code=413, message=_("The photo is too large (max 2 MB).")), 413


@app.errorhandler(414)
def uri_too_long(e):
    return render_template("error.html", code=414,
                           message=_("The web address or complaint ID is too long. Please shorten it and try again.")), 414


# --------------------------------------------------------------------------
# Directory API: State > District > Taluk > Gram Panchayat (used by the pickers)
# --------------------------------------------------------------------------
def directory_json(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        try:
            response = jsonify(view(*args, **kwargs))
        except directory.DirectoryMissing as e:
            return jsonify({"error": str(e)}), 503
        response.headers["Cache-Control"] = "public, max-age=86400"
        return response
    return wrapper


@app.route("/api/directory/states")
@directory_json
def api_states():
    return directory.states()


@app.route("/api/directory/districts")
@directory_json
def api_districts():
    return directory.districts(request.args.get("state", type=int) or 0)


@app.route("/api/directory/blocks")
@directory_json
def api_blocks():
    return directory.blocks(request.args.get("district", type=int) or 0)


@app.route("/api/directory/gps")
@directory_json
def api_gps():
    return directory.gps(district_code=request.args.get("district", type=int),
                         block_code=request.args.get("block", type=int) or 0)


# --------------------------------------------------------------------------
# Detect the area of a map pin: State > District > Taluk > Gram Panchayat > Ward
# --------------------------------------------------------------------------
_last_locate = {}                                   # user id -> time of the last lookup (simple rate limit)


@app.route("/api/locate")
@login_required("citizen")
def api_locate():
    """JSON: the official State/District/Taluk/Gram Panchayat (and a ward suggestion) for a pin.
    The browser may send the address names it got from Google (c=...); without them the server asks OpenStreetMap."""
    lat, lng, error = parse_coords(request.args.get("lat"), request.args.get("lng"))
    if error or lat is None:
        return jsonify({"ok": False, "error": error or _("No location given.")}), 400
    now = datetime.now()
    last = _last_locate.get(g.user.id)
    if last and (now - last).total_seconds() < 0.6:
        return jsonify({"ok": False, "error": _("Please wait a moment and try again.")}), 429
    _last_locate[g.user.id] = now

    names, address, source = [], "", "google"
    raw = request.args.get("c", "")
    if raw and len(raw) <= 6000:
        try:
            names = geo_match.names_from_google(json.loads(raw))
            address = (request.args.get("addr") or "")[:240]
        except ValueError:
            names = []
    if not names:
        source = "openstreetmap"
        try:
            names, address = geo_match.reverse_nominatim(lat, lng)
        except Exception:                            # no internet, blocked, timeout ...
            return jsonify({"ok": False, "error": _("Could not read the address of this spot. Please choose the "
                                                  "State, District, Taluk and Gram Panchayat yourself.")}), 502
    try:
        found = geo_match.match_address(names)
    except directory.DirectoryMissing as e:
        return jsonify({"ok": False, "error": str(e)}), 503

    # ward: written in the address, or the ward of complaints already pinned right next to this spot
    ward, ward_source, ward_detail = geo_match.ward_from_names(names, WARDS), None, ""
    if ward:
        ward_source, ward_detail = "address", _("Ward {ward} (named in the map address)", ward=ward)
    elif found["gp"]:
        rows = (db.session.query(Complaint.ward, Complaint.latitude, Complaint.longitude)
                .filter(Complaint.panchayat_id == found["gp"]["code"], Complaint.latitude.isnot(None))
                .order_by(Complaint.id.desc()).limit(500).all())
        ward, count = geo_match.ward_from_neighbours(rows, lat, lng)
        if ward in WARDS:
            ward_source = "neighbours"
            ward_detail = _("Ward {ward} (same as {count} complaint pinned within 400 m)" if count == 1
                            else "Ward {ward} (same as {count} complaints pinned within 400 m)", ward=ward, count=count)
        else:
            ward = None
    found.update({"ok": True, "address": address, "source": source,
                  "ward": {"value": ward, "source": ward_source, "detail": ward_detail} if ward else None})
    return jsonify(found)


# --------------------------------------------------------------------------
# Public pages: home, track, transparency, register, login, logout
# --------------------------------------------------------------------------
@app.route("/")
def index():
    total = Complaint.query.count()
    resolved = Complaint.query.filter_by(status="Resolved").count()
    pending = Complaint.query.filter(Complaint.status.notin_(["Resolved", "Rejected"])).count()
    stats = {"total": total, "resolved": resolved, "pending": pending,
             "rate": round(100 * resolved / total) if total else 0}
    return render_template("index.html", stats=stats, overdue_days=OVERDUE_DAYS)


@app.route("/track")
def track():
    """Track a complaint's progress (login required; restricted to the user's own Gram Panchayat)."""
    if not g.user:
        next_url = safe_next_url(request.full_path.rstrip("?"))
        flash(_("Please log in to track a complaint."), "error")
        return redirect(url_for("login", next=next_url) if next_url else url_for("login"))
    ref = request.args.get("ref", "").strip().upper()
    complaint = None
    if len(ref) > MAX_REF_LEN:
        flash(_("Complaint ID is too long (max {n} characters).", n=MAX_REF_LEN), "error")
        ref = ""
    elif ref:
        complaint = Complaint.query.filter_by(ref=ref).first()
        if not complaint:
            flash(_("No complaint found with that ID. Please check and try again."), "error")
        elif not can_track(complaint):
            flash(_("You can track only complaints of your own Gram Panchayat."), "error")
            complaint = None
    return render_template("track.html", ref=ref, c=complaint)


@app.route("/transparency")
def transparency():
    """Public page: only counts and averages. No names, numbers or descriptions."""
    state = parse_int(request.args.get("state"))
    district = parse_int(request.args.get("district"))
    block = parse_int(request.args.get("block"))
    gp = parse_int(request.args.get("gp"))
    query = Complaint.query.outerjoin(Panchayat, Complaint.panchayat_id == Panchayat.id)
    names, level = [], "all"
    try:
        if gp:
            chain = directory.gp_chain(gp)
            if chain:
                query = query.filter(Panchayat.id == gp)
                names = [chain["state_name"], chain["district_name"], chain["block_name"], chain["name"]]
                level = "gp"
        elif block:
            query = query.filter(Panchayat.block_code == block)
            names = [directory.name_of("state", state), directory.name_of("district", district),
                     directory.name_of("block", block)]
            level = "block"
        elif block == 0 and district:
            query = query.filter(Panchayat.district_code == district, Panchayat.block_code.is_(None))
            names = [directory.name_of("state", state), directory.name_of("district", district)]
            level = "block"
        elif district:
            query = query.filter(Panchayat.district_code == district)
            names = [directory.name_of("state", state), directory.name_of("district", district)]
            level = "district"
        elif state:
            query = query.filter(Panchayat.state_code == state)
            names = [directory.name_of("state", state)]
            level = "state"
    except directory.DirectoryMissing:
        pass
    complaints = query.all()
    stats = build_stats(complaints)
    rate = round(stats["resolved"] * 100 / stats["total"]) if stats["total"] else 0

    if level == "all":
        title_col, rows = "State / UT", group_rows(complaints, lambda c: c.panchayat.state_name if c.panchayat else _("Not set"))
    elif level == "state":
        title_col, rows = "District", group_rows(complaints, lambda c: c.panchayat.district_name)
    elif level == "district":
        title_col, rows = "Taluk / Block", group_rows(complaints, lambda c: c.panchayat.block_name or _("Directly under the district panchayat"))
    elif level == "block":
        title_col, rows = "Gram Panchayat", group_rows(complaints, lambda c: c.panchayat.name)
    else:
        title_col, rows = "Ward", group_rows(complaints, lambda c: c.ward)
        rows.sort(key=lambda r: int(r["label"]))
        for r in rows:
            r["label"] = _("Ward {n}", n=r["label"])
    top = rows[:12]
    charts = chart_data(stats, _("By {col}", col=_(title_col).lower()), [r["label"] for r in top], [r["received"] for r in top])
    init = {"state": state, "district": district, "block": block, "gp": gp} if level != "all" else {}
    return render_template("transparency.html", stats=stats, charts=charts, rows=rows, rate=rate,
                           title_col=title_col, scope=" › ".join(n for n in names if n) or _("All of India"),
                           init=init, now=datetime.now())


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(home_for(g.user))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "").strip()
        ward = request.form.get("ward", "")
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")
        panchayat = ensure_panchayat(request.form.get("panchayat_id"))
        errors = []
        name_err = name_error(name, "Enter your full name.")
        if name_err:
            errors.append(name_err)
        if not phone_ok(phone):
            errors.append(_("Enter a valid 10-digit mobile number."))
        if not panchayat:
            errors.append(_("Select your State, District, Taluk and Gram Panchayat."))
        if ward not in WARDS:
            errors.append(_("Select your ward."))
        pw_err = password_error(password)
        if pw_err:
            errors.append(pw_err)
        if password != confirm:
            errors.append(_("Passwords do not match."))
        if not errors and User.query.filter_by(phone=phone).first():
            errors.append(_("This mobile number is already registered. Please log in."))
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("register.html", form=request.form,
                                   init=picker_init(request.form.get("panchayat_id")))
        user = User(name=name, phone=phone, ward=ward, role="citizen", panchayat_id=panchayat.id)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash(_("Registration successful. Please log in."), "success")
        return redirect(url_for("login"))
    return render_template("register.html", form={}, init={})


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(home_for(g.user))
    next_url = safe_next_url(request.form.get("next") if request.method == "POST" else request.args.get("next", ""))
    if request.method == "POST":
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        ip = request.remote_addr or ""
        retry_after = login_locked_seconds(phone, ip)
        if retry_after > 0:
            mins = max(1, math.ceil(retry_after / 60))
            flash(_("Too many wrong passwords. Please wait {n} minute(s) and try again.", n=mins), "error")
            resp = make_response(render_template("login.html", next_url=next_url), 429)
            resp.headers["Retry-After"] = str(retry_after)
            return resp
        user = User.query.filter_by(phone=phone).first()
        if user and user.check_password(password):
            clear_login_attempts(phone)
            create_session(user)
            flash(_("Welcome, {name}.", name=user.name), "success")
            return redirect(next_url or home_for(user))
        record_failed_login(phone, ip)
        retry_after = login_locked_seconds(phone, ip)
        if retry_after > 0:
            mins = max(1, math.ceil(retry_after / 60))
            flash(_("Too many wrong passwords. Please wait {n} minute(s) and try again.", n=mins), "error")
            resp = make_response(render_template("login.html", next_url=next_url), 429)
            resp.headers["Retry-After"] = str(retry_after)
            return resp
        flash(_("Wrong mobile number or password."), "error")
    return render_template("login.html", next_url=next_url)


@app.route("/logout", methods=["GET", "POST"])
@login_required()
def logout():
    if request.method == "POST":                 # user pressed "Yes, logout"
        revoke_session()
        session.clear()
        flash(_("You have been logged out."), "success")
        return redirect(url_for("index"))
    return render_template("logout.html", home_url=home_for(g.user))   # ask first


# --------------------------------------------------------------------------
# Passwords: change, forgot (request), reset by the admin
# --------------------------------------------------------------------------
@app.route("/change-password", methods=["GET", "POST"])
@login_required()
def change_password():
    if request.method == "POST":
        current = request.form.get("current", "")
        new = request.form.get("new", "")
        confirm = request.form.get("confirm", "")
        pw_err = password_error(new, new=True)
        if not g.user.check_password(current):
            flash(_("Your current password is wrong."), "error")
        elif pw_err:
            flash(pw_err, "error")
        elif new != confirm:
            flash(_("The new passwords do not match."), "error")
        elif new == current:
            flash(_("The new password must be different from the current one."), "error")
        else:
            g.user.set_password(new)
            g.user.must_change_password = False
            revoke_all_user_sessions(g.user.id, keep_sid=session.get("sid"))
            db.session.commit()
            flash(_("Your password was changed."), "success")
            return redirect(home_for(g.user))
    return render_template("change_password.html")


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    """Sends a reset request to the Panchayat office. No SMS/email is needed."""
    if g.user:
        return redirect(url_for("change_password"))
    if request.method == "POST":
        phone = request.form.get("phone", "").strip()
        note = request.form.get("note", "").strip()[:100]
        if not phone_ok(phone):
            flash(_("Enter a valid 10-digit mobile number."), "error")
            return render_template("forgot_password.html", submitted=False)
        user = User.query.filter_by(phone=phone).first()
        already = user and PasswordRequest.query.filter_by(user_id=user.id, status="Pending").first()
        if user and user.role != "superadmin" and not already:
            db.session.add(PasswordRequest(user_id=user.id, note=note))
            db.session.commit()
        # same answer whether or not the number exists, so nobody can check who is registered
        return render_template("forgot_password.html", submitted=True)
    return render_template("forgot_password.html", submitted=False)


def issue_temp_password(user):
    """Give the user a random one-time password. They must change it at next login."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789"   # no confusing 0/O/1/l/I
    temp = "".join(secrets.choice(alphabet) for _ in range(8))
    user.set_password(temp)
    user.must_change_password = True
    revoke_all_user_sessions(user.id)
    clear_login_attempts(user.phone)
    return temp


def can_reset(user):
    """Super admin: anyone except another super admin. Panchayat admin: citizens and staff of their own Panchayat."""
    if g.user.role == "superadmin":
        return user.role != "superadmin"
    return (g.user.role == "admin" and user.role in ("citizen", "staff")
            and user.panchayat_id is not None and user.panchayat_id == g.user.panchayat_id)


def pending_requests():
    return [r for r in PasswordRequest.query.filter_by(status="Pending").order_by(PasswordRequest.id)
            if can_reset(r.user)]


@app.route("/admin/password-requests")
@login_required("admin", "superadmin")
def admin_password_requests():
    pending = pending_requests()
    recent = [r for r in PasswordRequest.query.filter(PasswordRequest.status != "Pending")
              .order_by(PasswordRequest.id.desc()).limit(40) if can_reset(r.user)][:10]
    return render_template("admin_password_requests.html", pending=pending, recent=recent)


@app.route("/admin/password-requests/<int:req_id>/reset", methods=["POST"])
@login_required("admin", "superadmin")
def admin_reset_request(req_id):
    req = db.session.get(PasswordRequest, req_id) or abort(404)
    if req.status != "Pending" or not can_reset(req.user):
        flash(_("This request was already handled."), "error")
        return redirect(url_for("admin_password_requests"))
    temp = issue_temp_password(req.user)
    req.status = "Done"
    req.handled_at = datetime.now()
    db.session.commit()
    return render_template("reset_done.html", user=req.user, temp=temp)   # shown once, not stored


@app.route("/admin/password-requests/<int:req_id>/dismiss", methods=["POST"])
@login_required("admin", "superadmin")
def admin_dismiss_request(req_id):
    req = db.session.get(PasswordRequest, req_id) or abort(404)
    if req.status == "Pending" and can_reset(req.user):
        req.status = "Dismissed"
        req.handled_at = datetime.now()
        db.session.commit()
        flash(_("Request dismissed."), "success")
    return redirect(url_for("admin_password_requests"))


@app.route("/admin/reset-by-phone", methods=["POST"])
@login_required("admin", "superadmin")
def admin_reset_by_phone():
    """For a person who walks into the office without having sent a request."""
    user = User.query.filter_by(phone=request.form.get("phone", "").strip()).first()
    if not user or not can_reset(user):
        flash(_("No citizen or staff account of your Gram Panchayat has that mobile number."), "error")
        return redirect(url_for("admin_password_requests"))
    temp = issue_temp_password(user)
    for req in PasswordRequest.query.filter_by(user_id=user.id, status="Pending"):
        req.status = "Done"
        req.handled_at = datetime.now()
    db.session.commit()
    return render_template("reset_done.html", user=user, temp=temp)


# --------------------------------------------------------------------------
# Citizen: submit complaint, list own complaints, same-problem
# --------------------------------------------------------------------------
@app.route("/submit", methods=["GET", "POST"])
@login_required("citizen")
def submit():
    registered_gp = ensure_panchayat(g.user.panchayat_id)
    if request.method == "POST":
        category = request.form.get("category", "")
        ward = request.form.get("ward", "")
        location = request.form.get("location", "").strip()
        description = request.form.get("description", "").strip()
        posted_raw = request.form.get("panchayat_id", "").strip()
        posted_gp = parse_int(posted_raw) if posted_raw else None
        lat, lng, coord_error = parse_coords(request.form.get("latitude"), request.form.get("longitude"))
        errors = []
        if not registered_gp:
            errors.append(_("Your account is not linked to a Gram Panchayat. Please contact the administrator."))
        elif posted_raw and posted_gp != registered_gp.id:
            errors.append(_("You can file complaints only for your registered Gram Panchayat: {name}.",
                            name=registered_gp.name))
        if category not in CATEGORIES:
            errors.append(_("Select a complaint category."))
        if ward not in WARDS:
            errors.append(_("Select a ward."))
        if not 10 <= len(description) <= 1000:
            errors.append(_("Describe the problem in 10 to 1000 characters."))
        if len(location) > 120:
            errors.append(_("Location is too long (max 120 characters)."))
        if coord_error:
            errors.append(coord_error)

        image_name = None
        if not errors:
            try:
                image_name = save_image(request.files.get("image"))
            except ValueError as e:
                errors.append(str(e))

        if not errors:                                   # block accidental duplicates
            since = datetime.now() - timedelta(hours=24)
            duplicate = Complaint.query.filter(
                Complaint.user_id == g.user.id, Complaint.category == category,
                Complaint.ward == ward, Complaint.panchayat_id == registered_gp.id,
                Complaint.description == description, Complaint.created_at >= since).first()
            if duplicate:
                flash(_("You already submitted this complaint ({ref}). Showing it below.", ref=duplicate.ref), "error")
                return redirect(url_for("complaint_detail", ref=duplicate.ref))

        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("submit.html", form=request.form, registered_gp=registered_gp)

        c = Complaint(user_id=g.user.id, panchayat_id=registered_gp.id, category=category, ward=ward,
                      location=location, latitude=lat, longitude=lng,
                      description=description, image=image_name)
        db.session.add(c)
        db.session.flush()                               # gives c.id
        c.ref = f"GP-{datetime.now().year}-{c.id:05d}"   # unique complaint ID
        add_update(c, "Submitted", "Complaint registered.", g.user)
        admins = User.query.filter_by(role="admin", panchayat_id=registered_gp.id).all()
        if admins:
            for admin in admins:
                notify(admin.id, f"New complaint {c.ref}: {category}, Ward {ward}.", c)
        else:                                            # nobody runs this Panchayat yet: tell the super admins
            for admin in User.query.filter_by(role="superadmin"):
                notify(admin.id, f"New complaint {c.ref}: {category}, Ward {ward}. "
                                 f"{registered_gp.name} has no admin yet.", c)
        notify(g.user.id, f"Your complaint {c.ref} was registered.", c)
        db.session.commit()
        flash(_("Complaint submitted. Your complaint ID is {ref}. Keep it to track progress.", ref=c.ref), "success")
        return redirect(url_for("complaint_detail", ref=c.ref))
    category = request.args.get("category", "")
    form = {"ward": g.user.ward, "panchayat_id": registered_gp.id if registered_gp else "",
            "category": category if category in CATEGORIES else ""}
    if not registered_gp:
        flash(_("Your account is not linked to a Gram Panchayat. Please contact the administrator."), "error")
    return render_template("submit.html", form=form, registered_gp=registered_gp)


@app.route("/my")
@login_required("citizen")
def my_complaints():
    joined_ids = db.session.query(Support.complaint_id).filter_by(user_id=g.user.id)
    items = (Complaint.query
             .filter(or_(Complaint.user_id == g.user.id, Complaint.id.in_(joined_ids)))
             .order_by(Complaint.id.desc()).all())
    return render_template("my_complaints.html", items=items)


@app.route("/similar")
@login_required("citizen")
def similar():
    """JSON list of open complaints in the same Gram Panchayat, category and ward (used by the submit form)."""
    category = request.args.get("category", "")
    ward = request.args.get("ward", "")
    gp = parse_int(request.args.get("gp"))
    if category not in CATEGORIES or ward not in WARDS or not gp or gp != g.user.panchayat_id:
        return jsonify([])
    rows = (Complaint.query
            .filter(Complaint.category == category, Complaint.ward == ward, Complaint.panchayat_id == gp,
                    Complaint.status.notin_(["Resolved", "Rejected"]))
            .order_by(Complaint.id.desc()).limit(10).all())
    result = []
    for c in rows:
        text = c.description if len(c.description) <= 140 else c.description[:140] + "..."
        result.append({
            "ref": c.ref, "description": text, "location": c.location or "",
            "status": c.status, "reporters": c.reporters,
            "filed": format_dt(c.created_at).split(",")[0],
            "mine": c.user_id == g.user.id, "joined": is_supporter(c, g.user.id),
        })
    return jsonify(result)


@app.route("/complaint/<ref>/support", methods=["POST"])
@login_required("citizen")
def support(ref):
    """'Same problem, add me': raises the reporter count instead of filing a duplicate."""
    c = Complaint.query.filter_by(ref=ref).first_or_404()
    if c.panchayat_id is None or g.user.panchayat_id is None or c.panchayat_id != g.user.panchayat_id:
        abort(403)
    if not c.is_open:
        flash(_("This complaint is already closed, so you cannot add yourself."), "error")
    elif c.user_id == g.user.id or is_supporter(c, g.user.id):
        flash(_("You are already part of this complaint."), "error")
    else:
        count = c.reporters + 1
        db.session.add(Support(complaint_id=c.id, user_id=g.user.id))
        # timeline entry has no name, so citizens never see each other's names
        add_update(c, c.status, f"Another citizen reported the same problem. {count} people are now affected.", None)
        notify(g.user.id, f"You were added to complaint {c.ref}. You will get updates on it.", c)
        notify(c.user_id, f"Another citizen reported the same problem as your complaint {c.ref} ({count} people).", c)
        if c.assigned_to:
            notify(c.assigned_to, f"Complaint {c.ref} is now reported by {count} people.", c)
        for admin in User.query.filter_by(role="admin", panchayat_id=c.panchayat_id):
            notify(admin.id, f"Complaint {c.ref} is now reported by {count} people.", c)
        db.session.commit()
        flash(_("You were added to complaint {ref}. You will receive its updates.", ref=c.ref), "success")
    return redirect(url_for("complaint_detail", ref=c.ref))


# --------------------------------------------------------------------------
# Complaint detail and status updates (owner, joined citizens, staff, admins)
# --------------------------------------------------------------------------
@app.route("/complaint/<ref>")
@login_required()
def complaint_detail(ref):
    c = Complaint.query.filter_by(ref=ref).first_or_404()
    if not can_view(c):
        abort(403)
    staff_list = []
    if manages(c):
        staff_list = User.query.filter_by(role="staff", panchayat_id=c.panchayat_id).order_by(User.name).all()
    return render_template("complaint_detail.html", c=c, staff_list=staff_list,
                           can_update=can_update(c) and c.is_open and c.assigned_to is not None,
                           can_assign=manages(c) and c.is_open, STAFF_STATUSES=STAFF_STATUSES)


@app.route("/complaint/<ref>/update", methods=["POST"])
@login_required("staff", "admin", "superadmin")
def update_status(ref):
    """Staff (assigned) or the Panchayat admin updates the status with a remark."""
    c = Complaint.query.filter_by(ref=ref).first_or_404()
    if not can_update(c):
        abort(403)
    if not c.is_open or c.assigned_to is None:
        flash(_("This complaint cannot be updated (it is closed or not yet assigned)."), "error")
        return redirect(url_for("complaint_detail", ref=c.ref))
    status = request.form.get("status", "")
    remark = request.form.get("remark", "").strip()[:300]
    if status not in STAFF_STATUSES:
        flash(_("Choose a valid status."), "error")
    elif status == "Rejected" and not remark:
        flash(_("Please write a reason when rejecting a complaint."), "error")
    else:
        c.status = status
        c.updated_at = datetime.now()
        c.resolved_at = datetime.now() if status == "Resolved" else None
        add_update(c, status, remark or f"Status changed to {status}.", g.user)
        for uid in watcher_ids(c):
            notify(uid, f"Complaint {c.ref} is now '{status}'." + (f" Remark: {remark}" if remark else ""), c)
        db.session.commit()
        flash(_("Status updated and the citizen has been notified."), "success")
    return redirect(url_for("complaint_detail", ref=c.ref))


@app.route("/notifications")
@login_required()
def notifications():
    items = (Notification.query.filter_by(user_id=g.user.id)
             .order_by(Notification.id.desc()).limit(50).all())
    unread_ids = {n.id for n in items if not n.is_read}
    for n in items:
        n.is_read = True
    db.session.commit()
    return render_template("notifications.html", items=items, unread_ids=unread_ids)


@app.route("/staff")
@login_required("staff")
def staff_dashboard():
    items = Complaint.query.filter_by(assigned_to=g.user.id).order_by(Complaint.id.desc()).all()
    return render_template("staff_dashboard.html", open_items=[c for c in items if c.is_open],
                           done_items=[c for c in items if not c.is_open])


# --------------------------------------------------------------------------
# Admin (Panchayat admin: own Gram Panchayat; super admin: all)
# --------------------------------------------------------------------------
@app.route("/admin")
@login_required("admin", "superadmin")
def admin_dashboard():
    complaints = admin_query().all()
    stats = build_stats(complaints)
    charts = chart_data(stats, _("By ward"), [_("W{n}", n=w) for w in stats["by_ward"]], list(stats["by_ward"].values()))
    extra = {}
    if g.user.role == "superadmin":
        has_admin = {u.panchayat_id for u in User.query.filter_by(role="admin")}
        extra = {
            "top_panchayats": group_rows(complaints, lambda c: c.panchayat.label if c.panchayat else _("Not set"))[:10],
            "without_admin": len({c.panchayat_id for c in complaints if c.panchayat_id and c.panchayat_id not in has_admin}),
            "admin_count": len(has_admin),
        }
    scope = g.user.panchayat.label if g.user.panchayat else _("All Gram Panchayats")
    return render_template("admin_dashboard.html", stats=stats, charts=charts, extra=extra, scope=scope)


def filter_complaints(args):
    """Complaints matching the filters in `args` (used by the list page and the CSV export)."""
    status = args.get("status", "")
    category = args.get("category", "")
    ward = args.get("ward", "")
    q = args.get("q", "").strip().upper()
    sort = args.get("sort", "")
    query = admin_query()
    if status in STATUSES:
        query = query.filter(Complaint.status == status)
    if category in CATEGORIES:
        query = query.filter(Complaint.category == category)
    if ward in WARDS:
        query = query.filter(Complaint.ward == ward)
    if q:
        query = query.filter(Complaint.ref.contains(q))
    state = parse_int(args.get("state"))
    if state and g.user.role == "superadmin":
        query = query.join(Panchayat, Complaint.panchayat_id == Panchayat.id).filter(Panchayat.state_code == state)
    month = parse_month(args.get("month", ""))
    if month:
        query = query.filter(Complaint.created_at >= month[0], Complaint.created_at < month[1])
    items = query.order_by(Complaint.id.desc()).all()
    if sort == "reports":                               # most reported problems first
        items.sort(key=lambda c: (-c.reporters, -c.id))
    return items


@app.route("/admin/complaints")
@login_required("admin", "superadmin")
def admin_complaints():
    items = filter_complaints(request.args)
    f = {key: request.args.get(key, "") for key in ("status", "category", "ward", "q", "sort", "state")}
    f["q"] = f["q"].strip().upper()
    states = []
    if g.user.role == "superadmin":
        seen = {p.state_code: p.state_name for p in Panchayat.query.all()}
        states = sorted(seen.items(), key=lambda kv: kv[1])
    return render_template("admin_complaints.html", items=items, staff_map=staff_by_panchayat(),
                           f=f, states=states)


@app.route("/admin/assign/<ref>", methods=["POST"])
@login_required("admin", "superadmin")
def assign(ref):
    c = Complaint.query.filter_by(ref=ref).first_or_404()
    if not manages(c):
        abort(403)
    staff = db.session.get(User, request.form.get("staff_id", type=int) or 0)
    if not staff or staff.role != "staff" or staff.panchayat_id != c.panchayat_id:
        flash(_("Select a staff member of this Gram Panchayat."), "error")
    elif not c.is_open:
        flash(_("This complaint is already closed."), "error")
    else:
        c.assigned_to = staff.id
        if c.status == "Submitted":
            c.status = "Assigned"
        c.updated_at = datetime.now()
        add_update(c, c.status, f"Assigned to {staff.name}.", g.user)
        notify(staff.id, f"Complaint {c.ref} ({c.category}, Ward {c.ward}) is assigned to you.", c)
        for uid in watcher_ids(c):
            notify(uid, f"Complaint {c.ref} has been assigned to {staff.name}.", c)
        db.session.commit()
        flash(_("{ref} assigned to {name}.", ref=c.ref, name=staff.name), "success")
    if request.form.get("back") == "detail":
        return redirect(url_for("complaint_detail", ref=c.ref))
    return redirect(url_for("admin_complaints"))


@app.route("/admin/staff", methods=["GET", "POST"])
@login_required("admin")
def admin_staff():
    """The Panchayat admin creates staff accounts for their own Gram Panchayat."""
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        errors = []
        name_err = name_error(name, "Enter the staff member's name.")
        if name_err:
            errors.append(name_err)
        if not phone_ok(phone):
            errors.append(_("Enter a valid 10-digit mobile number."))
        pw_err = password_error(password)
        if pw_err:
            errors.append(pw_err)
        if not errors and User.query.filter_by(phone=phone).first():
            errors.append(_("This mobile number is already registered."))
        if errors:
            for e in errors:
                flash(e, "error")
        else:
            staff = User(name=name, phone=phone, role="staff", panchayat_id=g.user.panchayat_id)
            staff.set_password(password)
            db.session.add(staff)
            db.session.commit()
            flash(_("Staff account created for {name}.", name=name), "success")
        return redirect(url_for("admin_staff"))
    staff_list = User.query.filter_by(role="staff", panchayat_id=g.user.panchayat_id).order_by(User.name).all()
    workload = {s.id: Complaint.query.filter_by(assigned_to=s.id).filter(
        Complaint.status.in_(["Assigned", "In Progress"])).count() for s in staff_list}
    return render_template("admin_staff.html", staff_list=staff_list, workload=workload)


@app.route("/superadmin/admins", methods=["GET", "POST"])
@login_required("superadmin")
def superadmin_admins():
    """The super admin creates the admin of each Gram Panchayat."""
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        panchayat = ensure_panchayat(request.form.get("panchayat_id"))
        errors = []
        name_err = name_error(name, "Enter the admin's name.")
        if name_err:
            errors.append(name_err)
        if not phone_ok(phone):
            errors.append(_("Enter a valid 10-digit mobile number."))
        if not panchayat:
            errors.append(_("Select the State, District, Taluk and Gram Panchayat this admin will run."))
        pw_err = password_error(password)
        if pw_err:
            errors.append(pw_err)
        if not errors and User.query.filter_by(phone=phone).first():
            errors.append(_("This mobile number is already registered."))
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("superadmin_admins.html", admins=panchayat_admins(), form=request.form,
                                   init=picker_init(request.form.get("panchayat_id")))
        admin = User(name=name, phone=phone, role="admin", panchayat_id=panchayat.id)
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()
        flash(_("Admin account created for {name}.", name=panchayat.name), "success")
        return redirect(url_for("superadmin_admins"))
    return render_template("superadmin_admins.html", admins=panchayat_admins(), form={}, init={})


def panchayat_admins():
    return User.query.filter_by(role="admin").order_by(User.name).all()


# --------------------------------------------------------------------------
# Map of complaints (needs a Google Maps key; without one it shows a list with map links)
# --------------------------------------------------------------------------
@app.route("/admin/map")
@login_required("admin", "superadmin")
def admin_map():
    pins = [c for c in admin_query().order_by(Complaint.id.desc()).all() if c.has_pin]
    data = [{"ref": c.ref, "lat": c.latitude, "lng": c.longitude, "status": c.status,
             "category": c.category, "ward": c.ward, "url": url_for("complaint_detail", ref=c.ref)} for c in pins]
    return render_template("admin_map.html", pins=pins, data=data)


# --------------------------------------------------------------------------
# Reports: CSV export and printable monthly report
# --------------------------------------------------------------------------
def parse_month(value):
    """'2026-11' -> (first moment of November, first moment of December), or None if invalid."""
    m = re.fullmatch(r"(\d{4})-(0[1-9]|1[0-2])", value or "")
    if not m or not 2000 <= int(m.group(1)) <= 2100:
        return None
    year, month = int(m.group(1)), int(m.group(2))
    end = datetime(year + 1, 1, 1) if month == 12 else datetime(year, month + 1, 1)
    return datetime(year, month, 1), end


def month_options():
    """Months from the first complaint up to now, newest first (for the drop-down)."""
    now = datetime.now()
    first = admin_query().order_by(Complaint.created_at).first()
    year, month = (first.created_at.year, first.created_at.month) if first else (now.year, now.month)
    options = []
    while (year, month) <= (now.year, now.month) and len(options) < 60:
        options.append(f"{year}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return list(reversed(options))


def csv_safe(value):
    """Stop Excel from running text such as =SUM(...) that a citizen typed (CSV injection)."""
    value = "" if value is None else str(value)
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


@app.route("/admin/reports")
@login_required("admin", "superadmin")
def admin_reports():
    return render_template("admin_reports.html", months=month_options(),
                           selected=datetime.now().strftime("%Y-%m"))


@app.route("/admin/export.csv")
@login_required("admin", "superadmin")
def admin_export():
    items = filter_complaints(request.args)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Complaint ID", "Category", "State", "District", "Taluk/Block", "Gram Panchayat", "Ward",
                     "Landmark", "Latitude", "Longitude", "Google Maps link", "Description", "Status",
                     "Reported by (people)", "Citizen name", "Mobile", "Assigned to", "Filed on",
                     "Last updated", "Resolved on", "Days to resolve"])
    fmt = "%Y-%m-%d %H:%M"
    for c in items:
        p = c.panchayat
        link = f"https://www.google.com/maps?q={c.latitude},{c.longitude}" if c.has_pin else ""
        writer.writerow([
            c.ref, c.category, p.state_name if p else "", p.district_name if p else "",
            (p.block_name or "") if p else "", p.name if p else "", c.ward,
            csv_safe(c.location), c.latitude if c.has_pin else "", c.longitude if c.has_pin else "", link,
            csv_safe(c.description), c.status, c.reporters, csv_safe(c.user.name), c.user.phone,
            csv_safe(c.staff.name if c.staff else ""),
            c.created_at.strftime(fmt), c.updated_at.strftime(fmt) if c.updated_at else "",
            c.resolved_at.strftime(fmt) if c.resolved_at else "",
            round(days_between(c.created_at, c.resolved_at), 1) if c.resolved_at else "",
        ])
    data = "\ufeff" + buffer.getvalue()               # the BOM makes Excel read the file as UTF-8
    filename = f"complaints_{datetime.now():%Y%m%d_%H%M}.csv"
    return Response(data, mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.route("/admin/report")
@login_required("admin", "superadmin")
def admin_report():
    """Printable monthly report (use the browser's Print, or Save as PDF)."""
    value = request.args.get("month", "")
    rng = parse_month(value)
    if not rng:
        if value:
            flash(_("Could not read the month. Showing the current month."), "error")
        value = datetime.now().strftime("%Y-%m")
        rng = parse_month(value)
    start, end = rng
    everything = admin_query().all()
    filed = [c for c in everything if start <= c.created_at < end]
    resolved = [c for c in everything if c.resolved_at and start <= c.resolved_at < end]
    categories = [{"name": name,
                   "filed": sum(1 for c in filed if c.category == name),
                   "resolved": sum(1 for c in resolved if c.category == name)} for name in CATEGORIES]
    ward_numbers = sorted({c.ward for c in filed} | {c.ward for c in resolved}, key=int)
    wards = [{"ward": w,
              "filed": sum(1 for c in filed if c.ward == w),
              "resolved": sum(1 for c in resolved if c.ward == w),
              "open": sum(1 for c in filed if c.ward == w and c.is_open)} for w in ward_numbers]
    staff_query = User.query.filter_by(role="staff").order_by(User.name)
    if g.user.role == "admin":
        staff_query = staff_query.filter_by(panchayat_id=g.user.panchayat_id)
    staff_rows = [{"name": u.name,
                   "assigned": sum(1 for c in filed if c.assigned_to == u.id),
                   "resolved": sum(1 for c in resolved if c.assigned_to == u.id)} for u in staff_query]
    scope = g.user.panchayat.label if g.user.panchayat else _("All Gram Panchayats")
    return render_template(
        "admin_report.html", month=value, filed=sorted(filed, key=lambda c: c.id),
        resolved_count=len(resolved),
        open_count=sum(1 for c in filed if c.is_open),
        rejected_count=sum(1 for c in filed if c.status == "Rejected"),
        avg_days=avg([days_between(c.created_at, c.resolved_at) for c in resolved]),
        categories=categories, wards=wards, staff_rows=staff_rows, scope=scope, now=datetime.now())


# --------------------------------------------------------------------------
# First-run setup and upgrade of older databases
# --------------------------------------------------------------------------
def ensure_columns():
    """db.create_all() only creates missing TABLES. This adds new COLUMNS to an older database."""
    from sqlalchemy import inspect, text
    quote = db.engine.dialect.identifier_preparer.quote
    wanted = {
        "user": [("must_change_password", "BOOLEAN NOT NULL DEFAULT FALSE"), ("panchayat_id", "INTEGER")],
        "complaint": [("panchayat_id", "INTEGER"), ("latitude", "FLOAT"), ("longitude", "FLOAT")],
    }
    inspector = inspect(db.engine)
    added_panchayat_column = False
    with db.engine.begin() as conn:
        for table, columns in wanted.items():
            have = {c["name"] for c in inspector.get_columns(table)}
            for name, ddl in columns:
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {quote(table)} ADD COLUMN {name} {ddl}"))
                    added_panchayat_column = added_panchayat_column or (table == "user" and name == "panchayat_id")
        if added_panchayat_column:
            # older versions had one admin for the whole portal: that person becomes the super admin
            conn.execute(text(f"UPDATE {quote('user')} SET role = 'superadmin' WHERE role = 'admin'"))


def seed_default_users():
    """The first super admin. Set ADMIN_PHONE and ADMIN_PASSWORD on a public server."""
    if User.query.count() == 0:
        admin = User(name="Super Admin", phone=os.environ.get("ADMIN_PHONE", "9999999999"), role="superadmin")
        admin.set_password(os.environ.get("ADMIN_PASSWORD", "admin123"))
        db.session.add(admin)
        db.session.commit()
        print("Super admin account created (see README for the local login).")


with app.app_context():
    db.create_all()
    ensure_columns()
    seed_default_users()

class PortalRequestHandler(WSGIRequestHandler):
    """Serve the portal's styled error page when Python's HTTP layer rejects an oversized URI (414)."""
    def send_error(self, code, message=None, explain=None):
        if code == 414:
            try:
                with app.test_request_context("/"):
                    g.lang = "en"
                    g.user = None
                    body = render_template(
                        "error.html", code=414,
                        message=_("The web address or complaint ID is too long. Please shorten it and try again.")
                    ).encode("utf-8")
                self.log_error("code %d, message %s", code, "URI Too Long")
                self.send_response(414, "URI Too Long")
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)
                return
            except Exception:
                pass
        super().send_error(code, message, explain)


if __name__ == "__main__":
    # debug=True auto-reloads while you edit. Turn it off when deploying.
    app.run(debug=True, request_handler=PortalRequestHandler)

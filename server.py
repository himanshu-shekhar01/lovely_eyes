#!/usr/bin/env python3
"""
Lovely Eyes — ASCII Video Studio
Zero-dependency full-stack backend (Python 3.12+ stdlib + SQLite).

Features:
- Manual UPI QR payment approval workflow (₹0 gateway fees)
- Private video storage outside public web root
- Secure expiring SHA-256-hashed download tokens
- Duplicate bank transaction reference (UTR) prevention at DB level
- Salted scrypt admin password hashing & HttpOnly session management
- Rate limiting, CSRF checks, strict input validation & security headers
- Automatic background cleanup of expired videos
"""

from __future__ import annotations

import base64
import collections
import datetime
import getpass
import hashlib
import hmac
import http.cookies
import json
import mimetypes
import os
import pathlib
import re
import secrets
import shutil
import sqlite3
import sys
import threading
import time
import urllib.parse
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT_DIR = pathlib.Path(__file__).resolve().parent

# ---------- Environment Loading ----------
def load_dotenv(path: pathlib.Path) -> None:
    """Minimal .env loader (real environment variables always take precedence)."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if key and key not in os.environ:
            os.environ[key] = val


load_dotenv(ROOT_DIR / ".env")


def env_int(name: str, default: int, min_val: int = 1) -> int:
    try:
        return max(min_val, int(os.environ.get(name, str(default)).strip()))
    except ValueError:
        return default


def env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def resolve_path(raw: str, default_rel: str) -> pathlib.Path:
    p = pathlib.Path((raw or default_rel).strip())
    return p if p.is_absolute() else (ROOT_DIR / p).resolve()


def env_int_list(name: str, default: list[int]) -> list[int]:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    vals = []
    for part in raw.split(","):
        try:
            n = int(part.strip())
            if n >= 1 and n not in vals:
                vals.append(n)
        except ValueError:
            continue
    return vals or default


CONFIG = {
    "HOST": os.environ.get("HOST", "0.0.0.0").strip(),
    "PORT": env_int("PORT", 8000, 1),
    "COOKIE_SECURE": env_bool("COOKIE_SECURE", False),
    "UPI_ID": os.environ.get("UPI_ID", "yourname@upi").strip(),
    "UPI_MERCHANT_NAME": os.environ.get("UPI_MERCHANT_NAME", "Lovely Eyes Studio").strip(),
    "UPI_QR_IMAGE_PATH": os.environ.get("UPI_QR_IMAGE_PATH", "assets/upi-qr-placeholder.svg").strip(),
    "VIDEO_PRICE_INR": env_int("VIDEO_PRICE_INR", 9, 1),
    "SUPPORT_AMOUNTS": env_int_list("SUPPORT_AMOUNTS", [9, 19, 29]),
    "PAYMENTS_ENABLED_DEFAULT": env_bool("PAYMENTS_ENABLED_DEFAULT", True),
    "ADMIN_USERNAME": os.environ.get("ADMIN_USERNAME", "admin").strip(),
    "ADMIN_PASSWORD_HASH": os.environ.get("ADMIN_PASSWORD_HASH", "").strip(),
    "ADMIN_PASSWORD": os.environ.get("ADMIN_PASSWORD", "").strip(),
    "SESSION_SECRET": os.environ.get("SESSION_SECRET", "").strip() or secrets.token_hex(32),
    "SUPPORT_EMAIL": os.environ.get("SUPPORT_EMAIL", "support@yourdomain.com").strip(),
    "DB_PATH": resolve_path(os.environ.get("DB_PATH", ""), "data/lovely_eyes.db"),
    "STORAGE_DIR": resolve_path(os.environ.get("STORAGE_DIR", ""), "storage"),
    "MAX_UPLOAD_MB": env_int("MAX_UPLOAD_MB", 50, 1),
    "DOWNLOAD_EXPIRY_HOURS": env_int("DOWNLOAD_EXPIRY_HOURS", 24, 1),
    "UNPAID_EXPIRY_HOURS": env_int("UNPAID_EXPIRY_HOURS", 24, 1),
    "REJECTED_CLEANUP_HOURS": env_int("REJECTED_CLEANUP_HOURS", 24, 1),
}

PRIVATE_DIR = CONFIG["STORAGE_DIR"] / "private"
EXPORTS_DIR = CONFIG["STORAGE_DIR"] / "exports"
MAX_UPLOAD_BYTES = CONFIG["MAX_UPLOAD_MB"] * 1024 * 1024
ADMIN_SESSION_HOURS = 12
CUSTOMER_COOKIE = "le_session"
ADMIN_COOKIE = "le_admin_session"

STATUS_AWAITING = "Awaiting payment"
STATUS_PENDING = "Pending verification"
STATUS_APPROVED = "Approved"
STATUS_REJECTED = "Rejected"
STATUS_EXPIRED = "Expired"
VALID_STATUSES = {STATUS_AWAITING, STATUS_PENDING, STATUS_APPROVED, STATUS_REJECTED, STATUS_EXPIRED}

ALLOWED_VIDEO_EXTS = {".mp4", ".mov", ".webm", ".m4v", ".mkv", ".ogv"}
ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".heic", ".heif"}
ALLOWED_MEDIA_EXTS = ALLOWED_VIDEO_EXTS | ALLOWED_IMAGE_EXTS
ALLOWED_STATIC_FILES = {
    "index.html",
    "styles.css",
    "app.js",
    "admin.html",
    "admin.css",
    "admin.js",
    "privacy.html",
    "terms.html",
    "refund.html",
    "contact.html",
    "eyes2.mp4",
}
PAGE_ROUTES = {
    "/": "index.html",
    "/index.html": "index.html",
    "/admin": "admin.html",
    "/admin/": "admin.html",
    "/privacy": "privacy.html",
    "/terms": "terms.html",
    "/refund": "refund.html",
    "/contact": "contact.html",
}

ORDER_ID_RE = re.compile(r"^LE-\d{6}-[A-Z0-9]{6}$")
UTR_RE = re.compile(r"^[A-Za-z0-9\-_]{6,32}$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9\-_]{24,128}$")

# ---------- Password Hashing (salted scrypt, stdlib) ----------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    n, r, p = 2**14, 8, 1
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, n_s, r_s, p_s, salt_b64, dk_b64 = stored_hash.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def compute_admin_password_hash() -> str | None:
    if CONFIG["ADMIN_PASSWORD_HASH"]:
        return CONFIG["ADMIN_PASSWORD_HASH"]
    if CONFIG["ADMIN_PASSWORD"]:
        return hash_password(CONFIG["ADMIN_PASSWORD"])
    return None


ADMIN_EFFECTIVE_HASH = compute_admin_password_hash()

# ---------- Helpers ----------
def utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def iso_now() -> str:
    return utc_now().isoformat(timespec="seconds").replace("+00:00", "Z")


def iso_after_hours(hours: int) -> str:
    return (utc_now() + datetime.timedelta(hours=hours)).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_iso(ts: str | None) -> datetime.datetime | None:
    if not ts:
        return None
    try:
        return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def generate_order_id() -> str:
    date_part = utc_now().strftime("%y%m%d")
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    rand_part = "".join(secrets.choice(alphabet) for _ in range(6))
    return f"LE-{date_part}-{rand_part}"


def sanitize_filename(name: str) -> str:
    base = os.path.basename((name or "video.mp4").replace("\\", "/"))
    base = re.sub(r"[^\w.\- ()]", "_", base).strip(" ._")
    if not base:
        base = "video.mp4"
    return base[:120]


def normalize_utr(val: str | None) -> str | None:
    if val is None:
        return None
    cleaned = val.strip().upper()
    return cleaned if cleaned else None


# ---------- Rate Limiter ----------
class RateLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, collections.deque[float]] = collections.defaultdict(collections.deque)

    def allow(self, bucket: str, ip: str, limit: int, window_sec: int) -> bool:
        key = f"{bucket}:{ip}"
        now = time.monotonic()
        cutoff = now - window_sec
        with self._lock:
            dq = self._hits[key]
            while dq and dq[0] < cutoff:
                dq.popleft()
            if len(dq) >= limit:
                return False
            dq.append(now)
            # Occasional housekeeping so dict never grows unbounded
            if len(self._hits) > 2000:
                stale = [k for k, v in self._hits.items() if not v or v[-1] < cutoff]
                for k in stale[:500]:
                    del self._hits[k]
            return True


RATE_LIMITER = RateLimiter()

# ---------- Database ----------
DB_LOCK = threading.Lock()


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(CONFIG["DB_PATH"], timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=10000;")
    return conn


def init_db_and_storage() -> None:
    CONFIG["DB_PATH"].parent.mkdir(parents=True, exist_ok=True)
    PRIVATE_DIR.mkdir(parents=True, exist_ok=True)
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)

    with DB_LOCK:
        conn = get_db()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS orders (
                    order_id TEXT PRIMARY KEY,
                    session_id_hash TEXT NOT NULL,
                    payer_name TEXT,
                    video_id TEXT NOT NULL UNIQUE,
                    video_filename TEXT NOT NULL,
                    stored_filename TEXT NOT NULL,
                    export_filename TEXT,
                    file_size_bytes INTEGER NOT NULL DEFAULT 0,
                    mime_type TEXT NOT NULL DEFAULT 'video/mp4',
                    amount INTEGER NOT NULL,
                    payment_status TEXT NOT NULL,
                    transaction_ref TEXT,
                    utr_requested INTEGER NOT NULL DEFAULT 0,
                    admin_note TEXT,
                    created_at TEXT NOT NULL,
                    submitted_at TEXT,
                    approved_at TEXT,
                    rejected_at TEXT,
                    download_token_hash TEXT,
                    download_expires_at TEXT,
                    download_count INTEGER NOT NULL DEFAULT 0,
                    files_deleted INTEGER NOT NULL DEFAULT 0
                );
            """)
            # Prevent the same bank transaction reference (UTR) from approving multiple orders
            conn.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_approved_utr_unique
                ON orders (UPPER(TRIM(transaction_ref)))
                WHERE transaction_ref IS NOT NULL
                  AND TRIM(transaction_ref) != ''
                  AND payment_status = 'Approved';
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_orders_session
                ON orders (session_id_hash, created_at DESC);
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_orders_status
                ON orders (payment_status, created_at DESC);
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_orders_token
                ON orders (download_token_hash)
                WHERE download_token_hash IS NOT NULL;
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS admin_sessions (
                    token_hash TEXT PRIMARY KEY,
                    username TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
            """)
            # Seed dynamic availability settings once
            default_enabled = "true" if CONFIG["PAYMENTS_ENABLED_DEFAULT"] else "false"
            conn.execute(
                "INSERT OR IGNORE INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)",
                ("payments_enabled", default_enabled, iso_now()),
            )
            conn.execute(
                "INSERT OR IGNORE INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)",
                (
                    "availability_message",
                    "Payments are temporarily paused while I'm unavailable. Please check back soon.",
                    iso_now(),
                ),
            )
        finally:
            conn.close()


def get_app_settings(conn: sqlite3.Connection) -> dict[str, str]:
    rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
    settings = {r["key"]: r["value"] for r in rows}
    return {
        "paymentsEnabled": settings.get("payments_enabled", "true").lower() == "true",
        "availabilityMessage": settings.get(
            "availability_message",
            "Payments are temporarily paused while I'm unavailable. Please check back soon.",
        ),
    }


def set_app_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        """
        INSERT INTO app_settings (key, value, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
        """,
        (key, value, iso_now()),
    )


def build_upi_query(order_id: str, amount: int) -> str:
    # Keep '@' unencoded in pa= because some GPay/PhonePe builds reject %40
    params = [
        ("pa", CONFIG["UPI_ID"]),
        ("pn", CONFIG["UPI_MERCHANT_NAME"]),
        ("am", f"{amount:.2f}"),
        ("cu", "INR"),
        ("tr", order_id),
        ("tn", f"Order-{order_id}"),
    ]
    return "&".join(
        f"{k}={urllib.parse.quote(v, safe='@-_.~')}" for k, v in params
    )


def build_upi_url(order_id: str, amount: int) -> str:
    return f"upi://pay?{build_upi_query(order_id, amount)}"


def build_upi_app_links(order_id: str, amount: int) -> dict[str, str]:
    q = build_upi_query(order_id, amount)
    return {
        "upiUrl": f"upi://pay?{q}",
        "upiQuery": q,
        "gpayIosUrl": f"tez://upi/pay?{q}",
        "phonepeUrl": f"phonepe://pay?{q}",
        "paytmUrl": f"paytmmp://pay?{q}",
    }


def serialize_order_for_customer(row: sqlite3.Row, include_token: str | None = None) -> dict:
    status = row["payment_status"]
    expires_at = row["download_expires_at"]
    exp_dt = parse_iso(expires_at)
    is_expired = bool(status == STATUS_APPROVED and exp_dt and utc_now() >= exp_dt)
    if is_expired:
        status = STATUS_EXPIRED

    payload = {
        "orderId": row["order_id"],
        "videoId": row["video_id"],
        "videoFilename": row["video_filename"],
        "mimeType": row["mime_type"],
        "payerName": row["payer_name"] or "",
        "amount": row["amount"],
        "status": status,
        "transactionRef": row["transaction_ref"] or "",
        "utrRequested": bool(row["utr_requested"]),
        "adminNote": row["admin_note"] or "",
        "createdAt": row["created_at"],
        "submittedAt": row["submitted_at"],
        "approvedAt": row["approved_at"],
        "downloadExpiresAt": expires_at,
        "hasExportedFile": bool(row["export_filename"] and not row["files_deleted"]),
        "hasSourceFile": bool(row["stored_filename"] and not row["files_deleted"]),
        "upiId": CONFIG["UPI_ID"],
        "upiMerchantName": CONFIG["UPI_MERCHANT_NAME"],
        **build_upi_app_links(row["order_id"], row["amount"]),
        "qrImageUrl": "/api/qr-image",
    }
    if include_token and status == STATUS_APPROVED:
        payload["downloadToken"] = include_token
        payload["sourceUrl"] = f"/api/downloads/{include_token}/source"
        payload["fileUrl"] = f"/api/downloads/{include_token}/file"
        payload["artifactUploadUrl"] = f"/api/downloads/{include_token}/artifact"
    return payload


def serialize_order_for_admin(row: sqlite3.Row) -> dict:
    return {
        "orderId": row["order_id"],
        "payerName": row["payer_name"] or "",
        "videoId": row["video_id"],
        "videoFilename": row["video_filename"],
        "fileSizeBytes": row["file_size_bytes"],
        "amount": row["amount"],
        "status": row["payment_status"],
        "transactionRef": row["transaction_ref"] or "",
        "utrRequested": bool(row["utr_requested"]),
        "adminNote": row["admin_note"] or "",
        "createdAt": row["created_at"],
        "submittedAt": row["submitted_at"],
        "approvedAt": row["approved_at"],
        "rejectedAt": row["rejected_at"],
        "downloadExpiresAt": row["download_expires_at"],
        "downloadCount": row["download_count"],
        "filesDeleted": bool(row["files_deleted"]),
    }


def make_download_token(order_id: str) -> str:
    """
    Deterministic-per-order HMAC token derived from secret + order_id + stored_hash salt
    Wait: we store SHA-256(token) in DB, and to let an approved customer recover their
    download link across page refreshes without storing the raw token in DB, we derive
    the token cleanly with HMAC(SESSION_SECRET, f"dl:{order_id}:{approved_at}") and
    store SHA-256(token) in DB. Knowing only the DB never reveals the secret or raw token!
    """
    return secrets.token_urlsafe(32)


def derive_session_download_token(order_id: str, approved_at: str) -> str:
    msg = f"download:{order_id}:{approved_at}".encode("utf-8")
    digest = hmac.new(CONFIG["SESSION_SECRET"].encode("utf-8"), msg, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def safe_unlink(path: pathlib.Path) -> bool:
    try:
        if path.is_file():
            path.unlink()
            return True
    except OSError:
        pass
    return False


def cleanup_expired_files() -> dict:
    now = utc_now()
    unpaid_cutoff = now - datetime.timedelta(hours=CONFIG["UNPAID_EXPIRY_HOURS"])
    rejected_cutoff = now - datetime.timedelta(hours=CONFIG["REJECTED_CLEANUP_HOURS"])
    deleted_files = 0
    expired_orders = 0

    with DB_LOCK:
        conn = get_db()
        try:
            rows = conn.execute(
                """
                SELECT order_id, payment_status, created_at, rejected_at,
                       download_expires_at, stored_filename, export_filename, files_deleted
                FROM orders
                WHERE files_deleted = 0
                   OR (payment_status = ? AND download_expires_at IS NOT NULL)
                """,
                (STATUS_APPROVED,),
            ).fetchall()

            for row in rows:
                status = row["payment_status"]
                should_delete = False
                mark_expired = False

                if status == STATUS_APPROVED:
                    exp = parse_iso(row["download_expires_at"])
                    if exp and now >= exp:
                        should_delete = True
                        mark_expired = True
                elif status == STATUS_AWAITING:
                    created = parse_iso(row["created_at"])
                    if created and created < unpaid_cutoff:
                        should_delete = True
                        mark_expired = True
                elif status == STATUS_REJECTED:
                    rej = parse_iso(row["rejected_at"]) or parse_iso(row["created_at"])
                    if rej and rej < rejected_cutoff:
                        should_delete = True
                elif status == STATUS_EXPIRED:
                    should_delete = True
                # NOTE: Never delete files while status is 'Pending verification'

                if should_delete and not row["files_deleted"]:
                    if row["stored_filename"]:
                        if safe_unlink(PRIVATE_DIR / row["stored_filename"]):
                            deleted_files += 1
                    if row["export_filename"]:
                        if safe_unlink(EXPORTS_DIR / row["export_filename"]):
                            deleted_files += 1
                    conn.execute(
                        "UPDATE orders SET files_deleted = 1, download_token_hash = NULL WHERE order_id = ?",
                        (row["order_id"],),
                    )
                if mark_expired:
                    conn.execute(
                        "UPDATE orders SET payment_status = ? WHERE order_id = ?",
                        (STATUS_EXPIRED, row["order_id"]),
                    )
                    expired_orders += 1

            # Remove expired admin sessions
            conn.execute("DELETE FROM admin_sessions WHERE expires_at <= ?", (iso_now(),))
        finally:
            conn.close()

    return {"deletedFiles": deleted_files, "expiredOrders": expired_orders}


def get_storage_stats() -> dict:
    total_bytes = 0
    file_count = 0
    for folder in (PRIVATE_DIR, EXPORTS_DIR):
        if folder.is_dir():
            for f in folder.iterdir():
                if f.is_file():
                    file_count += 1
                    total_bytes += f.stat().st_size
    return {"fileCount": file_count, "totalBytes": total_bytes}


def start_cleanup_daemon() -> None:
    def loop() -> None:
        while True:
            time.sleep(900)  # Every 15 minutes
            try:
                cleanup_expired_files()
            except Exception as exc:
                print(f"[cleanup] error: {exc}", file=sys.stderr)

    t = threading.Thread(target=loop, daemon=True)
    t.start()


# ---------- HTTP Request Handler ----------
class StudioHandler(BaseHTTPRequestHandler):
    server_version = "LovelyEyes/1.0"

    def log_message(self, format: str, *args) -> None:
        # Concise server logging without leaking tokens
        msg = format % args
        msg = re.sub(r"(/api/downloads/)[^/\s]+", r"\1[REDACTED]", msg)
        print(f"[{iso_now()}] {self.client_ip()} {msg}")

    def client_ip(self) -> str:
        xff = self.headers.get("X-Forwarded-For", "")
        if xff:
            return xff.split(",")[0].strip()
        return self.client_address[0] if self.client_address else "unknown"

    def get_cookies(self) -> dict[str, str]:
        raw = self.headers.get("Cookie", "")
        jar = http.cookies.SimpleCookie()
        try:
            jar.load(raw)
        except http.cookies.CookieError:
            return {}
        return {k: v.value for k, v in jar.items()}

    def build_cookie(self, name: str, value: str, max_age: int, same_site: str = "Lax") -> str:
        parts = [f"{name}={value}", "Path=/", "HttpOnly", f"SameSite={same_site}", f"Max-Age={max_age}"]
        if CONFIG["COOKIE_SECURE"]:
            parts.append("Secure")
        return "; ".join(parts)

    def send_security_headers(self, no_store: bool = False) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        if no_store:
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, private")
            self.send_header("Pragma", "no-cache")

    def send_json(self, status: int, data: dict, cookies: list[str] | None = None) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_security_headers(no_store=True)
        for ck in cookies or []:
            self.send_header("Set-Cookie", ck)
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, status: int, message: str) -> None:
        self.send_json(status, {"error": message})

    def read_json_body(self, max_bytes: int = 32768) -> dict | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        if length < 0 or length > max_bytes:
            return None
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            obj = json.loads(raw.decode("utf-8"))
            return obj if isinstance(obj, dict) else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None

    def get_or_create_customer_session(self) -> tuple[str, str | None]:
        cookies = self.get_cookies()
        token = cookies.get(CUSTOMER_COOKIE, "")
        if token and TOKEN_RE.match(token):
            return token, None
        new_token = secrets.token_urlsafe(32)
        cookie_hdr = self.build_cookie(CUSTOMER_COOKIE, new_token, max_age=60 * 60 * 24 * 30, same_site="Lax")
        return new_token, cookie_hdr

    def get_customer_session_hash(self) -> str | None:
        token = self.get_cookies().get(CUSTOMER_COOKIE, "")
        if token and TOKEN_RE.match(token):
            return sha256_hex(token)
        return None

    def require_admin(self) -> str | None:
        token = self.get_cookies().get(ADMIN_COOKIE, "")
        if not token or not TOKEN_RE.match(token):
            return None
        token_hash = sha256_hex(token)
        with DB_LOCK:
            conn = get_db()
            try:
                row = conn.execute(
                    "SELECT username, expires_at FROM admin_sessions WHERE token_hash = ?",
                    (token_hash,),
                ).fetchone()
                if not row:
                    return None
                exp = parse_iso(row["expires_at"])
                if not exp or utc_now() >= exp:
                    conn.execute("DELETE FROM admin_sessions WHERE token_hash = ?", (token_hash,))
                    return None
                return row["username"]
            finally:
                conn.close()

    def check_csrf_header(self) -> bool:
        # Require a custom header OR matching Origin on state-changing requests
        if self.headers.get("X-Requested-With") == "LovelyEyes":
            return True
        origin = self.headers.get("Origin")
        host = self.headers.get("Host")
        if origin and host:
            parsed = urllib.parse.urlparse(origin)
            return parsed.netloc == host
        return False

    def serve_file(self, path: pathlib.Path, content_type: str | None = None, download_name: str | None = None, no_store: bool = False) -> None:
        if not path.is_file():
            self.send_error_json(HTTPStatus.NOT_FOUND, "File not found.")
            return
        size = path.stat().st_size
        ctype = content_type or mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        if download_name:
            safe_name = sanitize_filename(download_name)
            self.send_header("Content-Disposition", f'attachment; filename="{safe_name}"')
        self.send_security_headers(no_store=no_store)
        self.end_headers()
        with path.open("rb") as f:
            shutil.copyfileobj(f, self.wfile, length=64 * 1024)

    # ---------- Routing ----------
    def do_HEAD(self) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_security_headers()
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        # Public API
        if path == "/api/config":
            return self.handle_get_config()
        if path == "/api/qr-image":
            return self.handle_get_qr_image(download=(query.get("download", ["0"])[0] == "1"))
        if path == "/api/orders/current":
            return self.handle_get_current_order()

        m_status = re.fullmatch(r"/api/orders/(LE-\d{6}-[A-Z0-9]{6})/status", path)
        if m_status:
            return self.handle_get_order_status(m_status.group(1))

        m_dl = re.fullmatch(r"/api/downloads/([A-Za-z0-9\-_]{24,128})/(source|file)", path)
        if m_dl:
            return self.handle_download(m_dl.group(1), m_dl.group(2))

        # Admin API
        if path == "/api/admin/me":
            return self.handle_admin_me()
        if path == "/api/admin/stats":
            return self.handle_admin_stats()
        if path == "/api/admin/orders":
            return self.handle_admin_list_orders(query)
        if path == "/api/admin/settings":
            return self.handle_admin_get_settings()

        # Block sensitive paths explicitly
        lower = path.lower()
        if any(s in lower for s in ("/storage", "/data", "/.env", ".db", "server.py", "/.git", "/venv")):
            return self.send_error_json(HTTPStatus.FORBIDDEN, "Forbidden.")

        # Clean HTML page routes
        if path in PAGE_ROUTES:
            target = ROOT_DIR / PAGE_ROUTES[path]
            no_store = path.startswith("/admin")
            return self.serve_file(target, "text/html; charset=utf-8", no_store=no_store)

        # Allow-listed static assets
        rel = path.lstrip("/")
        if rel in ALLOWED_STATIC_FILES:
            return self.serve_file(ROOT_DIR / rel)

        if rel.startswith("assets/"):
            candidate = (ROOT_DIR / rel).resolve()
            assets_root = (ROOT_DIR / "assets").resolve()
            if str(candidate).startswith(str(assets_root) + os.sep) and candidate.is_file():
                return self.serve_file(candidate)

        self.send_error_json(HTTPStatus.NOT_FOUND, "Not found.")

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if not self.check_csrf_header():
            return self.send_error_json(HTTPStatus.FORBIDDEN, "Invalid request origin.")

        if path == "/api/orders/upload":
            return self.handle_upload_video()

        if path == "/api/support/create":
            return self.handle_create_support_order()

        m_amount = re.fullmatch(r"/api/orders/(LE-\d{6}-[A-Z0-9]{6})/set-amount", path)
        if m_amount:
            return self.handle_set_order_amount(m_amount.group(1))

        m_submit = re.fullmatch(r"/api/orders/(LE-\d{6}-[A-Z0-9]{6})/submit-payment", path)
        if m_submit:
            return self.handle_submit_payment(m_submit.group(1))

        m_artifact = re.fullmatch(r"/api/downloads/([A-Za-z0-9\-_]{24,128})/artifact", path)
        if m_artifact:
            return self.handle_upload_artifact(m_artifact.group(1))

        # Admin routes
        if path == "/api/admin/login":
            return self.handle_admin_login()
        if path == "/api/admin/logout":
            return self.handle_admin_logout()
        if path == "/api/admin/settings":
            return self.handle_admin_update_settings()
        if path == "/api/admin/cleanup":
            return self.handle_admin_cleanup()

        m_action = re.fullmatch(r"/api/admin/orders/(LE-\d{6}-[A-Z0-9]{6})/(approve|reject|request-utr)", path)
        if m_action:
            return self.handle_admin_order_action(m_action.group(1), m_action.group(2))

        self.send_error_json(HTTPStatus.NOT_FOUND, "Not found.")

    # ---------- Public Handlers ----------
    def handle_get_config(self) -> None:
        if not RATE_LIMITER.allow("api", self.client_ip(), 120, 60):
            return self.send_error_json(HTTPStatus.TOO_MANY_REQUESTS, "Too many requests. Please slow down.")
        with DB_LOCK:
            conn = get_db()
            try:
                dyn = get_app_settings(conn)
            finally:
                conn.close()
        self.send_json(HTTPStatus.OK, {
            "upiId": CONFIG["UPI_ID"],
            "upiMerchantName": CONFIG["UPI_MERCHANT_NAME"],
            "qrImageUrl": "/api/qr-image",
            "videoPriceInr": CONFIG["VIDEO_PRICE_INR"],
            "supportAmounts": CONFIG["SUPPORT_AMOUNTS"],
            "supportEmail": CONFIG["SUPPORT_EMAIL"],
            "downloadExpiryHours": CONFIG["DOWNLOAD_EXPIRY_HOURS"],
            "maxUploadMb": CONFIG["MAX_UPLOAD_MB"],
            "paymentsEnabled": dyn["paymentsEnabled"],
            "availabilityMessage": dyn["availabilityMessage"],
        })

    def detect_image_mime(self, path: pathlib.Path) -> str | None:
        try:
            head = path.read_bytes()[:64]
        except OSError:
            return None
        if head.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if head.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png"
        if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
            return "image/webp"
        if head.startswith((b"GIF87a", b"GIF89a")):
            return "image/gif"
        stripped = head.lstrip()
        if stripped.startswith((b"<svg", b"<?xml")):
            return "image/svg+xml"
        return mimetypes.guess_type(str(path))[0]

    def handle_get_qr_image(self, download: bool = False) -> None:
        qr_path = resolve_path(CONFIG["UPI_QR_IMAGE_PATH"], "assets/upi-qr-placeholder.svg")
        if not qr_path.is_file():
            # If QR file was renamed or .env updated without restarting, re-check .env once
            env_file = ROOT_DIR / ".env"
            if env_file.is_file():
                for raw in env_file.read_text(encoding="utf-8").splitlines():
                    s = raw.strip()
                    if s.startswith("UPI_QR_IMAGE_PATH="):
                        fresh = s.split("=", 1)[1].strip().strip("'\"")
                        if fresh:
                            CONFIG["UPI_QR_IMAGE_PATH"] = fresh
                            qr_path = resolve_path(fresh, "assets/upi-qr-placeholder.svg")
                        break
        if not qr_path.is_file():
            qr_path = ROOT_DIR / "assets" / "upi-qr-placeholder.svg"
        if not qr_path.is_file():
            assets_dir = ROOT_DIR / "assets"
            if assets_dir.is_dir():
                for f in sorted(assets_dir.iterdir()):
                    if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg"):
                        qr_path = f
                        break
        mime = self.detect_image_mime(qr_path)
        dl_name = f"lovely-eyes-upi-qr{qr_path.suffix or '.jpg'}" if download else None
        self.serve_file(qr_path, content_type=mime, download_name=dl_name, no_store=True)

    def handle_upload_video(self) -> None:
        ip = self.client_ip()
        if not RATE_LIMITER.allow("upload", ip, 12, 600):
            return self.send_error_json(HTTPStatus.TOO_MANY_REQUESTS, "Upload limit reached. Please wait a few minutes.")

        with DB_LOCK:
            conn = get_db()
            try:
                dyn = get_app_settings(conn)
            finally:
                conn.close()

        if not dyn["paymentsEnabled"]:
            return self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, dyn["availabilityMessage"])

        try:
            content_len = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self.send_error_json(HTTPStatus.BAD_REQUEST, "Invalid Content-Length.")

        if content_len <= 0:
            return self.send_error_json(HTTPStatus.BAD_REQUEST, "Empty video upload.")
        if content_len > MAX_UPLOAD_BYTES:
            return self.send_error_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                f"Video exceeds the {CONFIG['MAX_UPLOAD_MB']} MB limit.",
            )

        raw_name = urllib.parse.unquote(self.headers.get("X-Video-Filename", "media.mp4"))
        filename = sanitize_filename(raw_name)
        ext = pathlib.Path(filename).suffix.lower()
        mime_type = (self.headers.get("Content-Type") or "application/octet-stream").split(";")[0].strip().lower()
        if not mime_type.startswith(("video/", "image/")) and mime_type != "application/octet-stream":
            return self.send_error_json(HTTPStatus.BAD_REQUEST, "Only video or photo files are allowed.")
        if ext not in ALLOWED_MEDIA_EXTS:
            if mime_type == "image/png":
                ext = ".png"
            elif mime_type in ("image/jpeg", "image/jpg"):
                ext = ".jpg"
            elif mime_type == "image/webp":
                ext = ".webp"
            elif mime_type == "image/gif":
                ext = ".gif"
            elif mime_type.startswith("image/"):
                ext = ".jpg"
            else:
                ext = ".mp4"
        if mime_type == "application/octet-stream":
            mime_type = mimetypes.guess_type(f"x{ext}")[0] or ("image/jpeg" if ext in ALLOWED_IMAGE_EXTS else "video/mp4")

        session_token, set_cookie = self.get_or_create_customer_session()
        session_hash = sha256_hex(session_token)
        video_id = uuid.uuid4().hex
        stored_name = f"{video_id}{ext}"
        dest = PRIVATE_DIR / stored_name

        bytes_written = 0
        try:
            remaining = content_len
            with dest.open("wb") as out:
                while remaining > 0:
                    chunk = self.rfile.read(min(64 * 1024, remaining))
                    if not chunk:
                        break
                    out.write(chunk)
                    bytes_written += len(chunk)
                    remaining -= len(chunk)
            if bytes_written == 0:
                safe_unlink(dest)
                return self.send_error_json(HTTPStatus.BAD_REQUEST, "Video upload failed (0 bytes received).")
        except OSError:
            safe_unlink(dest)
            return self.send_error_json(HTTPStatus.INTERNAL_SERVER_ERROR, "Could not save video.")

        order_id = generate_order_id()
        now = iso_now()
        with DB_LOCK:
            conn = get_db()
            try:
                conn.execute(
                    """
                    INSERT INTO orders (
                        order_id, session_id_hash, video_id, video_filename,
                        stored_filename, file_size_bytes, mime_type,
                        amount, payment_status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        order_id,
                        session_hash,
                        video_id,
                        filename,
                        stored_name,
                        bytes_written,
                        mime_type,
                        CONFIG["VIDEO_PRICE_INR"],
                        STATUS_AWAITING,
                        now,
                    ),
                )
                row = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
            finally:
                conn.close()

        cookies = [set_cookie] if set_cookie else None
        self.send_json(HTTPStatus.CREATED, {"order": serialize_order_for_customer(row)}, cookies=cookies)

    def handle_create_support_order(self) -> None:
        ip = self.client_ip()
        if not RATE_LIMITER.allow("support_create", ip, 20, 600):
            return self.send_error_json(HTTPStatus.TOO_MANY_REQUESTS, "Too many requests. Please wait a minute.")

        data = self.read_json_body()
        if data is None:
            return self.send_error_json(HTTPStatus.BAD_REQUEST, "Invalid JSON payload.")

        allowed = CONFIG["SUPPORT_AMOUNTS"]
        try:
            amount = int(data.get("amount", CONFIG["VIDEO_PRICE_INR"]))
        except (TypeError, ValueError):
            amount = CONFIG["VIDEO_PRICE_INR"]
        if amount not in allowed:
            amount = allowed[0]

        with DB_LOCK:
            conn = get_db()
            try:
                dyn = get_app_settings(conn)
            finally:
                conn.close()
        if not dyn["paymentsEnabled"]:
            return self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, dyn["availabilityMessage"])

        session_token, set_cookie = self.get_or_create_customer_session()
        session_hash = sha256_hex(session_token)
        order_id = generate_order_id()
        video_id = f"support-{uuid.uuid4().hex[:16]}"
        now = iso_now()

        with DB_LOCK:
            conn = get_db()
            try:
                conn.execute(
                    """
                    INSERT INTO orders (
                        order_id, session_id_hash, video_id, video_filename,
                        stored_filename, file_size_bytes, mime_type,
                        amount, payment_status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        order_id,
                        session_hash,
                        video_id,
                        f"Supporter Tip (₹{amount})",
                        "",
                        0,
                        "application/x-support",
                        amount,
                        STATUS_AWAITING,
                        now,
                    ),
                )
                row = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
            finally:
                conn.close()

        cookies = [set_cookie] if set_cookie else None
        self.send_json(HTTPStatus.CREATED, {"order": serialize_order_for_customer(row)}, cookies=cookies)

    def handle_set_order_amount(self, order_id: str) -> None:
        if not RATE_LIMITER.allow("set_amount", self.client_ip(), 30, 60):
            return self.send_error_json(HTTPStatus.TOO_MANY_REQUESTS, "Too many requests.")
        session_hash = self.get_customer_session_hash()
        if not session_hash:
            return self.send_error_json(HTTPStatus.UNAUTHORIZED, "Session not found.")

        data = self.read_json_body()
        if data is None:
            return self.send_error_json(HTTPStatus.BAD_REQUEST, "Invalid JSON payload.")

        try:
            amount = int(data.get("amount", 0))
        except (TypeError, ValueError):
            return self.send_error_json(HTTPStatus.BAD_REQUEST, "Invalid amount.")

        if amount not in CONFIG["SUPPORT_AMOUNTS"]:
            return self.send_error_json(HTTPStatus.BAD_REQUEST, "Selected support amount is not allowed.")

        with DB_LOCK:
            conn = get_db()
            try:
                row = conn.execute(
                    "SELECT * FROM orders WHERE order_id = ? AND session_id_hash = ?",
                    (order_id, session_hash),
                ).fetchone()
                if not row:
                    return self.send_error_json(HTTPStatus.NOT_FOUND, "Order not found.")
                if row["payment_status"] not in (STATUS_AWAITING, STATUS_REJECTED):
                    return self.send_error_json(HTTPStatus.CONFLICT, "Amount can only be changed before payment submission.")
                new_label = f"Supporter Tip (₹{amount})" if row["mime_type"] == "application/x-support" else row["video_filename"]
                conn.execute(
                    "UPDATE orders SET amount = ?, video_filename = ? WHERE order_id = ?",
                    (amount, new_label, order_id),
                )
                updated = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
            finally:
                conn.close()

        self.send_json(HTTPStatus.OK, {"order": serialize_order_for_customer(updated)})

    def handle_get_current_order(self) -> None:
        if not RATE_LIMITER.allow("poll", self.client_ip(), 60, 60):
            return self.send_error_json(HTTPStatus.TOO_MANY_REQUESTS, "Too many requests.")
        session_hash = self.get_customer_session_hash()
        if not session_hash:
            return self.send_json(HTTPStatus.OK, {"order": None})

        with DB_LOCK:
            conn = get_db()
            try:
                row = conn.execute(
                    """
                    SELECT * FROM orders
                    WHERE session_id_hash = ?
                    ORDER BY created_at DESC
                    LIMIT 1
                    """,
                    (session_hash,),
                ).fetchone()
            finally:
                conn.close()

        if not row:
            return self.send_json(HTTPStatus.OK, {"order": None})

        raw_token = None
        if row["payment_status"] == STATUS_APPROVED and row["approved_at"] and row["download_token_hash"]:
            candidate = derive_session_download_token(row["order_id"], row["approved_at"])
            if hmac.compare_digest(sha256_hex(candidate), row["download_token_hash"]):
                raw_token = candidate

        self.send_json(HTTPStatus.OK, {"order": serialize_order_for_customer(row, include_token=raw_token)})

    def handle_get_order_status(self, order_id: str) -> None:
        if not RATE_LIMITER.allow("poll", self.client_ip(), 60, 60):
            return self.send_error_json(HTTPStatus.TOO_MANY_REQUESTS, "Too many requests.")
        if not ORDER_ID_RE.match(order_id):
            return self.send_error_json(HTTPStatus.BAD_REQUEST, "Invalid order ID.")
        session_hash = self.get_customer_session_hash()
        if not session_hash:
            return self.send_error_json(HTTPStatus.UNAUTHORIZED, "Session not found.")

        with DB_LOCK:
            conn = get_db()
            try:
                row = conn.execute(
                    "SELECT * FROM orders WHERE order_id = ? AND session_id_hash = ?",
                    (order_id, session_hash),
                ).fetchone()
            finally:
                conn.close()

        if not row:
            return self.send_error_json(HTTPStatus.NOT_FOUND, "Order not found.")

        raw_token = None
        if row["payment_status"] == STATUS_APPROVED and row["approved_at"] and row["download_token_hash"]:
            candidate = derive_session_download_token(row["order_id"], row["approved_at"])
            if hmac.compare_digest(sha256_hex(candidate), row["download_token_hash"]):
                raw_token = candidate

        self.send_json(HTTPStatus.OK, {"order": serialize_order_for_customer(row, include_token=raw_token)})

    def handle_submit_payment(self, order_id: str) -> None:
        if not RATE_LIMITER.allow("submit_pay", self.client_ip(), 12, 600):
            return self.send_error_json(HTTPStatus.TOO_MANY_REQUESTS, "Too many payment submissions. Please wait.")
        session_hash = self.get_customer_session_hash()
        if not session_hash:
            return self.send_error_json(HTTPStatus.UNAUTHORIZED, "Session expired. Please re-upload your video.")

        data = self.read_json_body()
        if data is None:
            return self.send_error_json(HTTPStatus.BAD_REQUEST, "Invalid JSON payload.")

        payer_name = str(data.get("payerName", "")).strip()
        if len(payer_name) < 2 or len(payer_name) > 80:
            return self.send_error_json(HTTPStatus.BAD_REQUEST, "Please enter your UPI payer name (2–80 characters).")

        utr_raw = data.get("transactionRef", "")
        transaction_ref = normalize_utr(str(utr_raw)) if utr_raw else None
        if transaction_ref and not UTR_RE.match(transaction_ref):
            return self.send_error_json(
                HTTPStatus.BAD_REQUEST,
                "Transaction reference (UTR) should be 6–32 letters or digits.",
            )

        with DB_LOCK:
            conn = get_db()
            try:
                dyn = get_app_settings(conn)
                row = conn.execute(
                    "SELECT * FROM orders WHERE order_id = ? AND session_id_hash = ?",
                    (order_id, session_hash),
                ).fetchone()
                if not row:
                    return self.send_error_json(HTTPStatus.NOT_FOUND, "Order not found.")

                cur_status = row["payment_status"]
                if cur_status == STATUS_APPROVED:
                    return self.send_error_json(HTTPStatus.CONFLICT, "This order is already approved.")
                if cur_status == STATUS_EXPIRED:
                    return self.send_error_json(HTTPStatus.GONE, "This order has expired. Please upload the video again.")

                if not dyn["paymentsEnabled"] and cur_status == STATUS_AWAITING:
                    return self.send_error_json(HTTPStatus.SERVICE_UNAVAILABLE, dyn["availabilityMessage"])

                # Prevent reusing a UTR already attached to an Approved order
                if transaction_ref:
                    dup = conn.execute(
                        """
                        SELECT order_id FROM orders
                        WHERE UPPER(TRIM(transaction_ref)) = ?
                          AND payment_status = ?
                          AND order_id != ?
                        """,
                        (transaction_ref, STATUS_APPROVED, order_id),
                    ).fetchone()
                    if dup:
                        return self.send_error_json(
                            HTTPStatus.CONFLICT,
                            "This transaction reference has already been used for another order.",
                        )

                # Never trust frontend status: always force 'Pending verification'
                submitted_at = row["submitted_at"] or iso_now()
                # If customer is responding to an admin UTR request or retrying after rejection
                if cur_status == STATUS_PENDING and not row["utr_requested"] and not transaction_ref:
                    # Idempotent duplicate-submit guard
                    return self.send_json(HTTPStatus.OK, {"order": serialize_order_for_customer(row)})

                conn.execute(
                    """
                    UPDATE orders
                    SET payer_name = ?,
                        transaction_ref = COALESCE(?, transaction_ref),
                        payment_status = ?,
                        submitted_at = ?,
                        utr_requested = CASE WHEN ? IS NOT NULL THEN 0 ELSE utr_requested END,
                        admin_note = CASE WHEN payment_status = ? THEN NULL ELSE admin_note END
                    WHERE order_id = ?
                    """,
                    (
                        payer_name,
                        transaction_ref,
                        STATUS_PENDING,
                        submitted_at,
                        transaction_ref,
                        STATUS_REJECTED,
                        order_id,
                    ),
                )
                updated = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
            finally:
                conn.close()

        self.send_json(HTTPStatus.OK, {"order": serialize_order_for_customer(updated)})

    def verify_download_token(self, token: str) -> sqlite3.Row | None:
        if not TOKEN_RE.match(token):
            return None
        token_hash = sha256_hex(token)
        with DB_LOCK:
            conn = get_db()
            try:
                row = conn.execute(
                    "SELECT * FROM orders WHERE download_token_hash = ?",
                    (token_hash,),
                ).fetchone()
                if not row:
                    return None
                if row["payment_status"] != STATUS_APPROVED or row["files_deleted"]:
                    return None
                exp = parse_iso(row["download_expires_at"])
                if not exp or utc_now() >= exp:
                    return None
                return row
            finally:
                conn.close()

    def handle_download(self, token: str, kind: str) -> None:
        if not RATE_LIMITER.allow("download", self.client_ip(), 30, 60):
            return self.send_error_json(HTTPStatus.TOO_MANY_REQUESTS, "Too many download requests.")

        row = self.verify_download_token(token)
        if not row:
            return self.send_error_json(
                HTTPStatus.FORBIDDEN,
                "Download not authorized or link has expired.",
            )

        if kind == "source":
            target = PRIVATE_DIR / row["stored_filename"]
            if not target.is_file():
                return self.send_error_json(HTTPStatus.NOT_FOUND, "Video file is no longer available.")
            self.serve_file(target, content_type=row["mime_type"], no_store=True)
            return

        # kind == "file" (saved unwatermarked ASCII export)
        if not row["export_filename"]:
            return self.send_error_json(HTTPStatus.NOT_FOUND, "Exported ASCII file not yet generated.")
        target = EXPORTS_DIR / row["export_filename"]
        if not target.is_file():
            return self.send_error_json(HTTPStatus.NOT_FOUND, "Exported file is no longer available.")

        with DB_LOCK:
            conn = get_db()
            try:
                conn.execute(
                    "UPDATE orders SET download_count = download_count + 1 WHERE order_id = ?",
                    (row["order_id"],),
                )
            finally:
                conn.close()

        stem = pathlib.Path(row["video_filename"]).stem
        ext = target.suffix or ".webm"
        self.serve_file(target, download_name=f"{stem}-ascii{ext}", no_store=True)

    def handle_upload_artifact(self, token: str) -> None:
        """Allows the authorized approved session to cache its rendered clean ASCII video for re-download."""
        row = self.verify_download_token(token)
        if not row:
            return self.send_error_json(HTTPStatus.FORBIDDEN, "Not authorized.")

        try:
            content_len = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self.send_error_json(HTTPStatus.BAD_REQUEST, "Invalid Content-Length.")
        if content_len <= 0 or content_len > MAX_UPLOAD_BYTES * 2:
            return self.send_error_json(HTTPStatus.BAD_REQUEST, "Invalid export file size.")

        ctype = (self.headers.get("Content-Type") or "video/webm").split(";")[0].strip().lower()
        if "png" in ctype:
            ext = ".png"
        elif "mp4" in ctype:
            ext = ".mp4"
        else:
            ext = ".webm"
        export_name = f"{row['video_id']}-ascii{ext}"
        dest = EXPORTS_DIR / export_name

        remaining = content_len
        with dest.open("wb") as out:
            while remaining > 0:
                chunk = self.rfile.read(min(64 * 1024, remaining))
                if not chunk:
                    break
                out.write(chunk)
                remaining -= len(chunk)

        with DB_LOCK:
            conn = get_db()
            try:
                conn.execute(
                    "UPDATE orders SET export_filename = ?, download_count = download_count + 1 WHERE order_id = ?",
                    (export_name, row["order_id"]),
                )
            finally:
                conn.close()

        self.send_json(HTTPStatus.OK, {"ok": True, "fileUrl": f"/api/downloads/{token}/file"})

    # ---------- Admin Handlers ----------
    def handle_admin_login(self) -> None:
        if not RATE_LIMITER.allow("admin_login", self.client_ip(), 8, 900):
            return self.send_error_json(
                HTTPStatus.TOO_MANY_REQUESTS,
                "Too many login attempts. Please wait 15 minutes.",
            )

        if not ADMIN_EFFECTIVE_HASH:
            return self.send_error_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                "Admin password is not configured. Set ADMIN_PASSWORD_HASH (or ADMIN_PASSWORD) in .env.",
            )

        data = self.read_json_body()
        if not data:
            return self.send_error_json(HTTPStatus.BAD_REQUEST, "Invalid JSON payload.")

        username = str(data.get("username", "")).strip()
        password = str(data.get("password", ""))

        user_ok = hmac.compare_digest(username, CONFIG["ADMIN_USERNAME"])
        pass_ok = verify_password(password, ADMIN_EFFECTIVE_HASH)
        if not (user_ok and pass_ok):
            return self.send_error_json(HTTPStatus.UNAUTHORIZED, "Invalid username or password.")

        raw_token = secrets.token_urlsafe(32)
        token_hash = sha256_hex(raw_token)
        now = iso_now()
        exp = iso_after_hours(ADMIN_SESSION_HOURS)

        with DB_LOCK:
            conn = get_db()
            try:
                conn.execute(
                    "INSERT INTO admin_sessions (token_hash, username, created_at, expires_at) VALUES (?, ?, ?, ?)",
                    (token_hash, username, now, exp),
                )
            finally:
                conn.close()

        cookie = self.build_cookie(
            ADMIN_COOKIE,
            raw_token,
            max_age=ADMIN_SESSION_HOURS * 3600,
            same_site="Strict",
        )
        self.send_json(HTTPStatus.OK, {"authenticated": True, "username": username}, cookies=[cookie])

    def handle_admin_logout(self) -> None:
        token = self.get_cookies().get(ADMIN_COOKIE, "")
        if token:
            with DB_LOCK:
                conn = get_db()
                try:
                    conn.execute("DELETE FROM admin_sessions WHERE token_hash = ?", (sha256_hex(token),))
                finally:
                    conn.close()
        cookie = self.build_cookie(ADMIN_COOKIE, "", max_age=0, same_site="Strict")
        self.send_json(HTTPStatus.OK, {"authenticated": False}, cookies=[cookie])

    def handle_admin_me(self) -> None:
        username = self.require_admin()
        if not username:
            return self.send_error_json(HTTPStatus.UNAUTHORIZED, "Unauthorized.")
        self.send_json(HTTPStatus.OK, {"authenticated": True, "username": username})

    def handle_admin_stats(self) -> None:
        if not self.require_admin():
            return self.send_error_json(HTTPStatus.UNAUTHORIZED, "Unauthorized.")

        with DB_LOCK:
            conn = get_db()
            try:
                row = conn.execute(
                    """
                    SELECT
                        COUNT(*) AS total_orders,
                        COALESCE(SUM(CASE WHEN payment_status = ? THEN amount ELSE 0 END), 0) AS revenue,
                        COALESCE(SUM(CASE WHEN payment_status = ? THEN 1 ELSE 0 END), 0) AS awaiting_count,
                        COALESCE(SUM(CASE WHEN payment_status = ? THEN 1 ELSE 0 END), 0) AS pending_count,
                        COALESCE(SUM(CASE WHEN payment_status = ? THEN 1 ELSE 0 END), 0) AS approved_count,
                        COALESCE(SUM(CASE WHEN payment_status = ? THEN 1 ELSE 0 END), 0) AS rejected_count,
                        COALESCE(SUM(CASE WHEN payment_status = ? THEN 1 ELSE 0 END), 0) AS expired_count
                    FROM orders
                    """,
                    (
                        STATUS_APPROVED,
                        STATUS_AWAITING,
                        STATUS_PENDING,
                        STATUS_APPROVED,
                        STATUS_REJECTED,
                        STATUS_EXPIRED,
                    ),
                ).fetchone()
                # Also include Expired orders that WERE originally approved in revenue!
                hist_rev = conn.execute(
                    "SELECT COALESCE(SUM(amount), 0) AS rev FROM orders WHERE approved_at IS NOT NULL"
                ).fetchone()["rev"]
                dyn = get_app_settings(conn)
            finally:
                conn.close()

        storage = get_storage_stats()
        self.send_json(HTTPStatus.OK, {
            "totalRevenue": hist_rev,
            "totalOrders": row["total_orders"],
            "awaitingPayments": row["awaiting_count"],
            "pendingPayments": row["pending_count"],
            "approvedPayments": row["approved_count"],
            "rejectedPayments": row["rejected_count"],
            "expiredPayments": row["expired_count"],
            "paymentsEnabled": dyn["paymentsEnabled"],
            "availabilityMessage": dyn["availabilityMessage"],
            "videoPriceInr": CONFIG["VIDEO_PRICE_INR"],
            "storage": storage,
        })

    def handle_admin_list_orders(self, query: dict[str, list[str]]) -> None:
        if not self.require_admin():
            return self.send_error_json(HTTPStatus.UNAUTHORIZED, "Unauthorized.")

        status_filter = (query.get("status", [""])[0] or "").strip()
        search = (query.get("q", [""])[0] or "").strip()

        clauses = []
        params: list = []

        if status_filter and status_filter in VALID_STATUSES:
            clauses.append("payment_status = ?")
            params.append(status_filter)

        if search:
            like = f"%{search}%"
            clauses.append(
                "(order_id LIKE ? OR payer_name LIKE ? OR video_filename LIKE ? OR transaction_ref LIKE ?)"
            )
            params.extend([like, like, like, like])

        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"""
            SELECT * FROM orders
            {where}
            ORDER BY
                CASE payment_status
                    WHEN 'Pending verification' THEN 0
                    WHEN 'Awaiting payment' THEN 1
                    WHEN 'Approved' THEN 2
                    WHEN 'Rejected' THEN 3
                    ELSE 4
                END,
                COALESCE(submitted_at, created_at) DESC
            LIMIT 250
        """

        with DB_LOCK:
            conn = get_db()
            try:
                rows = conn.execute(sql, params).fetchall()
            finally:
                conn.close()

        self.send_json(HTTPStatus.OK, {"orders": [serialize_order_for_admin(r) for r in rows]})

    def handle_admin_order_action(self, order_id: str, action: str) -> None:
        if not self.require_admin():
            return self.send_error_json(HTTPStatus.UNAUTHORIZED, "Unauthorized.")

        data = self.read_json_body()
        if data is None:
            return self.send_error_json(HTTPStatus.BAD_REQUEST, "Invalid JSON payload.")

        note = str(data.get("adminNote", "")).strip()[:240] or None
        tx_ref = normalize_utr(str(data.get("transactionRef", ""))) if data.get("transactionRef") else None
        if tx_ref and not UTR_RE.match(tx_ref):
            return self.send_error_json(HTTPStatus.BAD_REQUEST, "Invalid transaction reference format.")

        with DB_LOCK:
            conn = get_db()
            try:
                row = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
                if not row:
                    return self.send_error_json(HTTPStatus.NOT_FOUND, "Order not found.")

                if action == "approve":
                    if row["payment_status"] == STATUS_APPROVED:
                        return self.send_json(HTTPStatus.OK, {"order": serialize_order_for_admin(row)})

                    final_utr = tx_ref or normalize_utr(row["transaction_ref"])
                    if final_utr:
                        dup = conn.execute(
                            """
                            SELECT order_id FROM orders
                            WHERE UPPER(TRIM(transaction_ref)) = ?
                              AND payment_status = ?
                              AND order_id != ?
                            """,
                            (final_utr, STATUS_APPROVED, order_id),
                        ).fetchone()
                        if dup:
                            return self.send_error_json(
                                HTTPStatus.CONFLICT,
                                f"UTR '{final_utr}' is already used to approve order {dup['order_id']}.",
                            )

                    approved_at = iso_now()
                    expires_at = iso_after_hours(CONFIG["DOWNLOAD_EXPIRY_HOURS"])
                    raw_token = derive_session_download_token(order_id, approved_at)
                    token_hash = sha256_hex(raw_token)

                    try:
                        conn.execute(
                            """
                            UPDATE orders
                            SET payment_status = ?,
                                transaction_ref = ?,
                                utr_requested = 0,
                                admin_note = ?,
                                approved_at = ?,
                                download_token_hash = ?,
                                download_expires_at = ?
                            WHERE order_id = ?
                            """,
                            (STATUS_APPROVED, final_utr, note, approved_at, token_hash, expires_at, order_id),
                        )
                    except sqlite3.IntegrityError:
                        return self.send_error_json(
                            HTTPStatus.CONFLICT,
                            "This bank transaction reference has already been used for another order.",
                        )

                elif action == "reject":
                    if row["payment_status"] == STATUS_APPROVED:
                        return self.send_error_json(HTTPStatus.CONFLICT, "Approved orders cannot be rejected.")
                    conn.execute(
                        """
                        UPDATE orders
                        SET payment_status = ?,
                            rejected_at = ?,
                            utr_requested = 0,
                            admin_note = ?
                        WHERE order_id = ?
                        """,
                        (STATUS_REJECTED, iso_now(), note or "Payment could not be verified. Please check and retry.", order_id),
                    )

                elif action == "request-utr":
                    if row["payment_status"] not in (STATUS_PENDING, STATUS_AWAITING):
                        return self.send_error_json(HTTPStatus.CONFLICT, "UTR can only be requested on pending orders.")
                    conn.execute(
                        """
                        UPDATE orders
                        SET utr_requested = 1,
                            admin_note = ?
                        WHERE order_id = ?
                        """,
                        (note or "Please enter your 12-digit UPI transaction reference (UTR) so we can verify your payment.", order_id),
                    )

                updated = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
            finally:
                conn.close()

        self.send_json(HTTPStatus.OK, {"order": serialize_order_for_admin(updated)})

    def handle_admin_get_settings(self) -> None:
        if not self.require_admin():
            return self.send_error_json(HTTPStatus.UNAUTHORIZED, "Unauthorized.")
        with DB_LOCK:
            conn = get_db()
            try:
                dyn = get_app_settings(conn)
            finally:
                conn.close()
        self.send_json(HTTPStatus.OK, dyn)

    def handle_admin_update_settings(self) -> None:
        if not self.require_admin():
            return self.send_error_json(HTTPStatus.UNAUTHORIZED, "Unauthorized.")
        data = self.read_json_body()
        if data is None:
            return self.send_error_json(HTTPStatus.BAD_REQUEST, "Invalid JSON payload.")

        with DB_LOCK:
            conn = get_db()
            try:
                if "paymentsEnabled" in data:
                    val = "true" if bool(data["paymentsEnabled"]) else "false"
                    set_app_setting(conn, "payments_enabled", val)
                if "availabilityMessage" in data:
                    msg = str(data["availabilityMessage"]).strip()[:240]
                    if msg:
                        set_app_setting(conn, "availability_message", msg)
                dyn = get_app_settings(conn)
            finally:
                conn.close()

        self.send_json(HTTPStatus.OK, dyn)

    def handle_admin_cleanup(self) -> None:
        if not self.require_admin():
            return self.send_error_json(HTTPStatus.UNAUTHORIZED, "Unauthorized.")
        result = cleanup_expired_files()
        result["storage"] = get_storage_stats()
        self.send_json(HTTPStatus.OK, result)


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--hash-password":
        pw = getpass.getpass("Enter admin password to hash: ")
        if len(pw) < 8:
            print("Warning: use a password with at least 8 characters.", file=sys.stderr)
        print("\nAdd this to your .env file:")
        print(f"ADMIN_PASSWORD_HASH={hash_password(pw)}")
        return

    init_db_and_storage()
    cleanup_expired_files()
    start_cleanup_daemon()

    if not ADMIN_EFFECTIVE_HASH:
        print(
            "[WARN] No ADMIN_PASSWORD_HASH or ADMIN_PASSWORD configured. "
            "Admin login at /admin will be disabled until you set one in .env.",
            file=sys.stderr,
        )

    addr = (CONFIG["HOST"], CONFIG["PORT"])
    httpd = ThreadingHTTPServer(addr, StudioHandler)
    print(f"Lovely Eyes Studio running on http://{CONFIG['HOST']}:{CONFIG['PORT']}")
    print(f"  Customer site : http://127.0.0.1:{CONFIG['PORT']}/")
    print(f"  Admin panel   : http://127.0.0.1:{CONFIG['PORT']}/admin")
    print(f"  Price         : ₹{CONFIG['VIDEO_PRICE_INR']}  |  UPI: {CONFIG['UPI_ID']}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()

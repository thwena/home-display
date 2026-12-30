"""Local credentials and revocable management access."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import secrets
import sqlite3
from time import time

from .config import atomic_write


API_SCOPES = ("read", "control", "emergency", "entity_status", "display_unlock")


def private_directory(path):
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.stat().st_mode & 0o077:
        raise ValueError("State directory must have mode 0700")
    return path


def password_hash(value):
    from argon2 import PasswordHasher
    return PasswordHasher().hash(value)


def verify_hash(encoded, value):
    from argon2 import PasswordHasher
    from argon2.exceptions import VerificationError
    try:
        from argon2.exceptions import InvalidHashError
    except ImportError:
        from argon2.exceptions import InvalidHash as InvalidHashError
    if len(value) > 512:
        return False
    try:
        return PasswordHasher().verify(encoded, value)
    except (InvalidHashError, VerificationError):
        return False


def enroll_pin(directory, pin, replace=False):
    file = private_directory(directory) / "pin"
    if file.exists() and not replace:
        raise ValueError("PIN is already enrolled")
    if not 4 <= len(pin) <= 32 or set(pin) - set("123456"):
        raise ValueError("Use 4–32 presses using digits 1–6")
    record = {"hash": password_hash(pin), "length": len(pin), "alphabet": "123456", "keys": 6}
    atomic_write(file, json.dumps(record).encode())


class PinVerifier:
    def __init__(self, directory, clock=time):
        self.path = private_directory(directory) / "pin"
        self.clock = clock
        self.failures = 0
        self.next = 0

    def record(self):
        if self.path.is_file():
            return json.loads(self.path.read_text())
        return {}

    def __call__(self, pin):
        now = self.clock()
        if now < self.next or not self.path.is_file():
            return False
        if verify_hash(self.record()["hash"], pin):
            self.failures = 0
            return True
        self.failures += 1
        self.next = now + min(60, 2 ** min(self.failures, 6))
        return False


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Store:
    def __init__(self, directory):
        self.path = private_directory(directory) / "access.sqlite3"
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS accounts (
                    username TEXT PRIMARY KEY, password TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS access (
                    digest TEXT PRIMARY KEY, label TEXT NOT NULL, scope TEXT NOT NULL,
                    expiry INTEGER NOT NULL, csrf TEXT
                );
                CREATE TABLE IF NOT EXISTS managed_access (
                    digest TEXT PRIMARY KEY, label TEXT UNIQUE NOT NULL, scope TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit (
                    at INTEGER NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL
                );
                PRAGMA user_version=1;
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path)
        try:
            with db:
                yield db
        finally:
            db.close()

    def enroll(self, username, password, replace=False):
        if not 1 <= len(username) <= 80 or not 12 <= len(password) <= 512:
            raise ValueError("Use a username and a password of at least 12 characters")
        encoded = password_hash(password)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM accounts").fetchone() and not replace:
                raise ValueError("An administrator is already enrolled")
            db.execute("DELETE FROM accounts")
            db.execute("DELETE FROM access WHERE scope LIKE 'browser%'")
            db.execute("INSERT INTO accounts VALUES (?, ?)", (username, encoded))

    def login(self, username, password):
        with self.connect() as db:
            row = db.execute("SELECT password FROM accounts WHERE username = ?", (username,)).fetchone()
        if row and verify_hash(row[0], password):
            return self.issue(username, "browser", 8 * 3600)
        return None

    def issue(self, label, scope, duration):
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(24) if scope.startswith("browser") else None
        with self.connect() as db:
            db.execute("DELETE FROM access WHERE expiry <= ?", (int(time()),))
            db.execute("INSERT INTO access VALUES (?, ?, ?, ?, ?)",
                       (fingerprint(token), label, scope, int(time()) + duration, csrf))
        return token, csrf

    def sync_api_keys(self, entries):
        if not isinstance(entries, list):
            raise ValueError("Managed API keys must be a list")
        desired = set()
        labels = set()
        digests = set()
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != {"label", "scope", "token"}:
                raise ValueError("Each managed API key requires label, scope, and token")
            label, scope, token = entry["label"], entry["scope"], entry["token"]
            if (not isinstance(label, str) or not 1 <= len(label.strip()) <= 80
                    or len(label) > 80 or not label.isprintable()
                    or scope not in API_SCOPES or not isinstance(token, str)
                    or not 32 <= len(token) <= 512 or not token.isascii()
                    or not token.isprintable() or any(char.isspace() for char in token)):
                raise ValueError("Invalid managed API key label, scope, or token format")
            digest = fingerprint(token)
            if label in labels or digest in digests:
                raise ValueError("Managed API key labels and tokens must be unique")
            labels.add(label)
            digests.add(digest)
            desired.add((digest, label, scope))
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for digest in digests:
                if db.execute("SELECT 1 FROM access WHERE digest = ? AND expiry > ?",
                              (digest, int(time()))).fetchone():
                    raise ValueError("A managed API key duplicates an existing active credential")
            current = set(db.execute("SELECT digest, label, scope FROM managed_access"))
            if current == desired:
                return False
            db.execute("DELETE FROM managed_access")
            db.executemany("INSERT INTO managed_access VALUES (?, ?, ?)", desired)
            return True

    def access(self, token):
        with self.connect() as db:
            digest = fingerprint(token)
            return db.execute(
                "SELECT label, scope, csrf FROM access WHERE digest = ? AND expiry > ? "
                "UNION ALL SELECT label, scope, NULL FROM managed_access WHERE digest = ? LIMIT 1",
                (digest, int(time()), digest),
            ).fetchone()

    def revoke(self, token):
        with self.connect() as db:
            digest = fingerprint(token)
            db.execute("DELETE FROM access WHERE digest = ?", (digest,))
            db.execute("DELETE FROM managed_access WHERE digest = ?", (digest,))

    def audit(self, actor, action):
        with self.connect() as db:
            db.execute("INSERT INTO audit VALUES (?, ?, ?)", (int(time()), actor, action))

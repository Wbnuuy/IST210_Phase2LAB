"""
Database Abstraction Layer for XYZ Urgent Care LOB Application.

Supports two relational backends configured via .env:
  - sqlite   : Zero-config local SQLite 3 database (auto-initialized from schema_and_seed_sqlite.sql)
  - azuresql : Microsoft Azure SQL Database via pyodbc (ODBC Driver 18)

Security & Data Hygiene:
  - Credentials are loaded exclusively from environment variables (.env).
  - Every SQL helper accepts parameterized arguments (? placeholders) to prevent SQL injection.
  - Transactions are explicitly committed or rolled back on error.
"""

import decimal
import os
import sqlite3
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv(*args, **kwargs):
        return False

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_SQLITE_PATH = BASE_DIR / "data" / "xyz_urgent_care.db"
SQLITE_SEED_FILE = BASE_DIR / "schema_and_seed_sqlite.sql"

try:
    import pyodbc
except ImportError:
    pyodbc = None


def get_db_backend() -> str:
    """Return active relational backend ('sqlite' or 'azuresql')."""
    backend = os.getenv("DB_BACKEND", "").strip().lower()
    if backend in ("sqlite", "azuresql"):
        return backend
    if os.getenv("DB_SERVER", "").strip():
        return "azuresql"
    return "sqlite"


def get_sqlite_path() -> Path:
    """Resolve SQLite database path from environment or default."""
    raw = os.getenv("SQLITE_PATH", "").strip()
    if not raw:
        return DEFAULT_SQLITE_PATH
    p = Path(raw)
    return p if p.is_absolute() else (BASE_DIR / p)


def init_sqlite_db(force_reset: bool = False) -> None:
    """Initialize SQLite schema & seed data if missing or when force_reset=True."""
    db_path = get_sqlite_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    needs_init = force_reset or not db_path.exists()
    if not needs_init:
        check_conn = sqlite3.connect(str(db_path))
        try:
            row = check_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='Patient';"
            ).fetchone()
            needs_init = row is None
        finally:
            check_conn.close()

    if needs_init:
        sql_script = SQLITE_SEED_FILE.read_text(encoding="utf-8")
        conn = sqlite3.connect(str(db_path))
        try:
            conn.executescript(sql_script)
            conn.commit()
        finally:
            conn.close()


def get_db_connection():
    """
    Establish a connection to the configured relational database.
    Caller is responsible for commit/rollback and closing the connection.
    """
    backend = get_db_backend()

    if backend == "azuresql":
        if pyodbc is None:
            raise RuntimeError(
                "pyodbc is not installed. Run `pip install pyodbc` or set DB_BACKEND=sqlite in .env."
            )
        server = os.getenv("DB_SERVER", "").strip()
        database = os.getenv("DB_DATABASE", "ist210-db-dong").strip()
        username = os.getenv("DB_USERNAME", "").strip()
        password = os.getenv("DB_PASSWORD", "").strip()
        driver = os.getenv("DB_DRIVER", "{ODBC Driver 18 for SQL Server}").strip()

        if not server or not username or not password:
            raise ValueError(
                "Azure SQL configuration incomplete. Ensure DB_SERVER, DB_USERNAME, "
                "and DB_PASSWORD are set in your .env file."
            )

        conn_str = (
            f"DRIVER={driver};"
            f"SERVER={server};"
            f"DATABASE={database};"
            f"UID={username};"
            f"PWD={password};"
            "Encrypt=yes;"
            "TrustServerCertificate=no;"
            "Connection Timeout=30;"
        )
        conn = pyodbc.connect(conn_str, autocommit=False)
        return conn

    # Default: SQLite with strict foreign key enforcement
    init_sqlite_db(force_reset=False)
    conn = sqlite3.connect(str(get_sqlite_path()), isolation_level="DEFERRED")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _normalize_value(val):
    """Convert Decimal values (e.g., from pyodbc) to float for JSON/Jinja compatibility."""
    if isinstance(val, decimal.Decimal):
        return float(val)
    return val


def _rows_to_dicts(cursor, rows) -> list[dict]:
    """Convert DB-API cursor rows to a list of plain dictionaries."""
    if not cursor.description or not rows:
        return []
    columns = [col[0] for col in cursor.description]
    return [{col: _normalize_value(val) for col, val in zip(columns, row)} for row in rows]


def query_all(conn, sql: str, params: tuple = ()) -> list[dict]:
    """Execute a parameterized SELECT query and return all rows as dicts."""
    cursor = conn.cursor()
    cursor.execute(sql, params)
    rows = cursor.fetchall()
    return _rows_to_dicts(cursor, rows)


def query_one(conn, sql: str, params: tuple = ()) -> dict | None:
    """Execute a parameterized SELECT query and return the first row as a dict or None."""
    cursor = conn.cursor()
    cursor.execute(sql, params)
    row = cursor.fetchone()
    if row is None or not cursor.description:
        return None
    columns = [col[0] for col in cursor.description]
    return {col: _normalize_value(val) for col, val in zip(columns, row)}


def execute_write(conn, sql: str, params: tuple = ()) -> int:
    """Execute a parameterized INSERT/UPDATE/DELETE and return affected row count."""
    cursor = conn.cursor()
    cursor.execute(sql, params)
    return cursor.rowcount


def execute_insert_get_id(conn, sql: str, params: tuple = ()) -> int:
    """Execute a parameterized INSERT and return the generated identity primary key."""
    cursor = conn.cursor()
    cursor.execute(sql, params)
    if get_db_backend() == "azuresql":
        cursor.execute("SELECT CAST(SCOPE_IDENTITY() AS INT);")
        row = cursor.fetchone()
        return int(row[0]) if row and row[0] is not None else 0
    return int(cursor.lastrowid or 0)


def is_integrity_error(exc: Exception) -> bool:
    """Return True if exception represents a relational FK/CHECK/UNIQUE integrity violation."""
    if isinstance(exc, sqlite3.IntegrityError):
        return True
    if pyodbc is not None and isinstance(exc, pyodbc.IntegrityError):
        return True
    msg = str(exc).lower()
    return any(
        token in msg
        for token in (
            "constraint",
            "foreign key",
            "integrity",
            "547",
            "2627",
            "2601",
            "rule 1",
            "rule 3",
            "rule 5",
        )
    )

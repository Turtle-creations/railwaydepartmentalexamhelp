import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from config import DATABASE_BACKEND, DATABASE_DSN, DATABASE_HOST, DATABASE_PORT, DATA_DIR, POSTGRES_CONFIG
from utils.logging_utils import get_logger


logger = get_logger(__name__)


class PostgresCursorAdapter:
    _AUTO_INCREMENT_COLUMNS = {
        "users": "user_id",
        "categories": "category_id",
        "sub_exams": "sub_exam_id",
        "exams": "exam_id",
        "exam_sets": "set_id",
        "questions": "question_id",
        "question_reports": "report_id",
        "notifications": "notification_id",
        "premium_plans": "plan_id",
        "quiz_attempts": "attempt_id",
        "support_messages": "support_id",
        "user_activity_logs": "log_id",
    }

    def __init__(self, cursor, sql: str):
        self._cursor = cursor
        self._sql = sql
        self._buffered_row = None
        self.lastrowid = None

    def execute(self, sql: str, params=None):
        self._sql = sql
        query = sql.replace("datetime('now')", "CURRENT_TIMESTAMP").replace("?", "%s")
        normalized = sql.strip().lower()
        returning_column = None
        match = re.match(r"insert\s+into\s+([a-z_]+)", normalized)
        if match and "returning" not in normalized:
            table_name = match.group(1)
            returning_column = self._AUTO_INCREMENT_COLUMNS.get(table_name)
            if returning_column:
                query = f"{query} RETURNING {returning_column}"

        self._cursor.execute(query, params or ())
        if returning_column:
            row = self._cursor.fetchone()
            self._buffered_row = row
            if row:
                self.lastrowid = row[returning_column]
        return self

    def fetchone(self):
        if self._buffered_row is not None:
            row = self._buffered_row
            self._buffered_row = None
            return row
        return self._cursor.fetchone()

    def fetchall(self):
        rows = []
        if self._buffered_row is not None:
            rows.append(self._buffered_row)
            self._buffered_row = None
        rows.extend(self._cursor.fetchall())
        return rows

    @property
    def rowcount(self):
        return self._cursor.rowcount


class PostgresConnectionAdapter:
    def __init__(self, connection):
        self._connection = connection

    def execute(self, sql: str, params=None):
        cursor = self._connection.cursor()
        return PostgresCursorAdapter(cursor, sql).execute(sql, params)

    def close(self):
        self._connection.close()

    def commit(self):
        self._connection.commit()

    def rollback(self):
        self._connection.rollback()


class Database:
    def __init__(self, backend: str, dsn: str):
        self.backend = backend
        self.dsn = dsn
        self._initialized = False

    @property
    def is_sqlite(self) -> bool:
        return self.backend == "sqlite"

    @property
    def is_postgres(self) -> bool:
        return self.backend == "postgres"

    def initialize(self):
        if self._initialized:
            return

        if self.is_sqlite:
            DATA_DIR.mkdir(parents=True, exist_ok=True)

        with self.connection() as conn:
            if self.is_sqlite:
                conn.executescript(self._sqlite_schema())
                self._ensure_column(conn, "users", "login_identifier", "TEXT")
                self._ensure_column(conn, "users", "email", "TEXT")
                self._ensure_column(conn, "users", "phone_number", "TEXT")
                self._ensure_column(conn, "users", "password_hash", "TEXT")
                self._ensure_column(conn, "users", "user_role", "TEXT NOT NULL DEFAULT 'user'")
                self._ensure_column(conn, "users", "website_name", "TEXT")
                self._ensure_column(conn, "users", "telegram_first_name", "TEXT")
                self._ensure_column(conn, "users", "telegram_username", "TEXT")
                self._ensure_column(conn, "users", "telegram_full_name", "TEXT")
                self._ensure_column(conn, "users", "is_premium", "INTEGER NOT NULL DEFAULT 0")
                self._ensure_column(conn, "users", "premium_expires_at", "TEXT")
                self._ensure_column(conn, "users", "daily_question_date", "TEXT")
                self._ensure_column(conn, "users", "daily_question_count", "INTEGER NOT NULL DEFAULT 0")
                self._ensure_column(conn, "users", "pdf_generation_count", "INTEGER NOT NULL DEFAULT 0")
                self._ensure_column(conn, "users", "quiz_played", "INTEGER NOT NULL DEFAULT 0")
                self._ensure_column(conn, "users", "correct_answers", "INTEGER NOT NULL DEFAULT 0")
                self._ensure_column(conn, "users", "wrong_answers", "INTEGER NOT NULL DEFAULT 0")
                self._ensure_column(conn, "users", "score", "REAL NOT NULL DEFAULT 0")
                self._ensure_column(conn, "users", "updated_at", "TEXT NOT NULL DEFAULT ''")
                self._ensure_exam_hierarchy_tables(conn)
                self._ensure_column(conn, "exam_sets", "is_premium_locked", "INTEGER NOT NULL DEFAULT 0")
                self._ensure_column(conn, "exam_sets", "position", "INTEGER")
                self._ensure_column(conn, "support_messages", "admin_chat_id", "INTEGER")
                self._ensure_column(conn, "support_messages", "admin_message_id", "INTEGER")
                self._ensure_column(conn, "processed_webhooks", "payment_id", "TEXT")
                self._ensure_column(conn, "processed_webhooks", "order_id", "TEXT")
                self._ensure_column(conn, "processed_webhooks", "last_seen_at", "TEXT")
                self._ensure_column(conn, "processed_webhooks", "duplicate_count", "INTEGER NOT NULL DEFAULT 0")
                self._ensure_column(conn, "payment_orders", "payment_id", "TEXT")
                self._ensure_column(conn, "payment_orders", "callback_verified", "INTEGER NOT NULL DEFAULT 0")
                self._ensure_column(conn, "payment_orders", "webhook_verified", "INTEGER NOT NULL DEFAULT 0")
                self._ensure_column(conn, "payment_orders", "callback_status", "TEXT NOT NULL DEFAULT 'pending'")
                self._ensure_column(conn, "payment_orders", "webhook_status", "TEXT NOT NULL DEFAULT 'pending'")
                self._ensure_column(conn, "payment_orders", "failure_reason", "TEXT")
                self._ensure_column(conn, "payment_orders", "last_error", "TEXT")
                self._ensure_column(conn, "payment_orders", "raw_callback_data", "TEXT")
                self._ensure_column(conn, "payment_orders", "webhook_event_type", "TEXT")
                self._ensure_column(conn, "payment_orders", "error_reason", "TEXT")
                self._ensure_column(conn, "payment_orders", "checkout_opened_at", "TEXT")
                self._ensure_column(conn, "payment_orders", "payment_submitted_at", "TEXT")
                self._ensure_column(conn, "payment_orders", "callback_received_at", "TEXT")
                self._ensure_column(conn, "payment_orders", "webhook_received_at", "TEXT")
                self._ensure_column(conn, "payment_orders", "premium_activated_at", "TEXT")
                self._ensure_column(conn, "payment_orders", "payment_status", "TEXT NOT NULL DEFAULT 'pending'")
                self._ensure_column(conn, "payment_orders", "premium_result", "TEXT")
                self._ensure_column(conn, "payment_orders", "updated_at", "TEXT NOT NULL DEFAULT ''")
                self._ensure_column(conn, "password_reset_requests", "requested_ip", "TEXT")
                self._ensure_column(conn, "password_reset_requests", "otp_verified_at", "TEXT")
                self._ensure_column(conn, "password_reset_requests", "used_at", "TEXT")
                self._ensure_column(conn, "password_reset_requests", "reset_token_hash", "TEXT")
                self._ensure_column(conn, "password_reset_requests", "reset_expires_at", "TEXT")
                self._ensure_column(conn, "password_reset_requests", "password_reset_at", "TEXT")
                self._ensure_column(conn, "telegram_account_links", "telegram_first_name", "TEXT")
            else:
                self._initialize_postgres(conn)

            self._ensure_column(conn, "users", "login_identifier", "TEXT")
            self._ensure_column(conn, "users", "email", "TEXT")
            self._ensure_column(conn, "users", "phone_number", "TEXT")
            self._ensure_column(conn, "users", "password_hash", "TEXT")
            self._ensure_column(conn, "users", "user_role", "TEXT NOT NULL DEFAULT 'user'")
            self._ensure_column(conn, "users", "role", "TEXT NOT NULL DEFAULT 'user'")
            self._ensure_column(conn, "users", "website_name", "TEXT")
            self._ensure_column(conn, "users", "telegram_first_name", "TEXT")
            self._ensure_column(conn, "users", "telegram_username", "TEXT")
            self._ensure_column(conn, "users", "telegram_full_name", "TEXT")
            self._ensure_column(conn, "users", "is_premium", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "users", "premium_expires_at", "TEXT")
            self._ensure_column(conn, "users", "daily_question_date", "TEXT")
            self._ensure_column(conn, "users", "daily_question_count", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "users", "pdf_generation_count", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "users", "quiz_played", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "users", "correct_answers", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "users", "wrong_answers", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "users", "score", "REAL NOT NULL DEFAULT 0")
            self._ensure_column(conn, "users", "updated_at", "TEXT NOT NULL DEFAULT ''")
            self._ensure_exam_hierarchy_tables(conn)
            self._ensure_column(conn, "exam_sets", "is_premium_locked", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "exam_sets", "position", "INTEGER")
            self._ensure_column(conn, "support_messages", "admin_chat_id", "INTEGER")
            self._ensure_column(conn, "support_messages", "admin_message_id", "INTEGER")
            self._ensure_column(conn, "processed_webhooks", "payment_id", "TEXT")
            self._ensure_column(conn, "processed_webhooks", "order_id", "TEXT")
            self._ensure_column(conn, "processed_webhooks", "last_seen_at", "TEXT")
            self._ensure_column(conn, "processed_webhooks", "duplicate_count", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "payment_orders", "payment_id", "TEXT")
            self._ensure_column(conn, "payment_orders", "callback_verified", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "payment_orders", "webhook_verified", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "payment_orders", "callback_status", "TEXT NOT NULL DEFAULT 'pending'")
            self._ensure_column(conn, "payment_orders", "webhook_status", "TEXT NOT NULL DEFAULT 'pending'")
            self._ensure_column(conn, "payment_orders", "failure_reason", "TEXT")
            self._ensure_column(conn, "payment_orders", "last_error", "TEXT")
            self._ensure_column(conn, "payment_orders", "raw_callback_data", "TEXT")
            self._ensure_column(conn, "payment_orders", "webhook_event_type", "TEXT")
            self._ensure_column(conn, "payment_orders", "error_reason", "TEXT")
            self._ensure_column(conn, "payment_orders", "checkout_opened_at", "TEXT")
            self._ensure_column(conn, "payment_orders", "payment_submitted_at", "TEXT")
            self._ensure_column(conn, "payment_orders", "callback_received_at", "TEXT")
            self._ensure_column(conn, "payment_orders", "webhook_received_at", "TEXT")
            self._ensure_column(conn, "payment_orders", "premium_activated_at", "TEXT")
            self._ensure_column(conn, "payment_orders", "payment_status", "TEXT NOT NULL DEFAULT 'pending'")
            self._ensure_column(conn, "payment_orders", "premium_result", "TEXT")
            self._ensure_column(conn, "payment_orders", "updated_at", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "password_reset_requests", "requested_ip", "TEXT")
            self._ensure_column(conn, "password_reset_requests", "otp_verified_at", "TEXT")
            self._ensure_column(conn, "password_reset_requests", "used_at", "TEXT")
            self._ensure_column(conn, "password_reset_requests", "reset_token_hash", "TEXT")
            self._ensure_column(conn, "password_reset_requests", "reset_expires_at", "TEXT")
            self._ensure_column(conn, "password_reset_requests", "password_reset_at", "TEXT")
            self._ensure_column(conn, "telegram_account_links", "telegram_first_name", "TEXT")
            self._sync_user_role_columns(conn)
            self._ensure_user_activity_logs_table(conn)

            conn.execute(
                """
                UPDATE users
                SET website_name = COALESCE(NULLIF(website_name, ''), NULLIF(full_name, ''))
                WHERE COALESCE(NULLIF(website_name, ''), '') = ''
                """
            )
            conn.execute(
                """
                UPDATE users
                SET telegram_username = COALESCE(NULLIF(telegram_username, ''), NULLIF(username, ''))
                WHERE COALESCE(NULLIF(telegram_username, ''), '') = ''
                """
            )
            conn.execute(
                """
                UPDATE users
                SET telegram_full_name = COALESCE(NULLIF(telegram_full_name, ''), NULLIF(full_name, ''))
                WHERE COALESCE(NULLIF(telegram_full_name, ''), '') = '' AND COALESCE(NULLIF(username, ''), '') <> ''
                """
            )
            users_telegram_name_expr = "COALESCE(NULLIF(telegram_full_name, ''), NULLIF(full_name, ''))"
            account_links_name_expr = "COALESCE(NULLIF(telegram_full_name, ''), '')"
            conn.execute(
                f"""
                UPDATE users
                SET telegram_first_name = COALESCE(
                    NULLIF(telegram_first_name, ''),
                    {self._first_word_sql(users_telegram_name_expr)}
                )
                WHERE COALESCE(NULLIF(telegram_first_name, ''), '') = ''
                """
            )
            conn.execute(
                f"""
                UPDATE telegram_account_links
                SET telegram_first_name = COALESCE(
                    NULLIF(telegram_first_name, ''),
                    {self._first_word_sql(account_links_name_expr)}
                )
                WHERE COALESCE(NULLIF(telegram_first_name, ''), '') = ''
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS premium_plans (
                    plan_id INTEGER PRIMARY KEY,
                    plan_key TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    price INTEGER NOT NULL,
                    duration_days INTEGER NOT NULL,
                    billing_period TEXT NOT NULL,
                    benefits TEXT,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS telegram_link_tokens (
                    token_id TEXT PRIMARY KEY,
                    website_user_id BIGINT NOT NULL,
                    token_hash TEXT NOT NULL UNIQUE,
                    expires_at TEXT NOT NULL,
                    allow_relink INTEGER NOT NULL DEFAULT 0,
                    used_at TEXT,
                    consumed_by_telegram_user_id BIGINT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS telegram_account_links (
                    website_user_id BIGINT NOT NULL UNIQUE,
                    telegram_user_id BIGINT NOT NULL UNIQUE,
                    telegram_username TEXT,
                    telegram_first_name TEXT,
                    telegram_full_name TEXT,
                    phone_number TEXT,
                    linked_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (website_user_id, telegram_user_id)
                )
                """
            )

            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_login_identifier ON users(login_identifier) WHERE login_identifier IS NOT NULL"
            )
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users(email) WHERE email IS NOT NULL"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_password_reset_email_created ON password_reset_requests(email, created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_password_reset_user_created ON password_reset_requests(user_id, created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_users_phone_number ON users(phone_number)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_questions_set_question ON questions(set_id, question_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_questions_exam_set ON questions(exam_id, set_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_exam_sets_exam_id ON exam_sets(exam_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_sub_exams_category_id ON sub_exams(category_id, name)"
            )
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_exams_sub_exam_id ON exams(sub_exam_id) WHERE sub_exam_id IS NOT NULL"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_quiz_attempts_user_created ON quiz_attempts(user_id, created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_payment_orders_user_created ON payment_orders(user_id, created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_payment_orders_status_created ON payment_orders(status, created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_payments_order_id ON payments(order_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_payments_user_timestamp ON payments(user_id, timestamp DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_processed_webhooks_payment_id ON processed_webhooks(payment_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_processed_webhooks_order_id ON processed_webhooks(order_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_support_messages_created_at ON support_messages(created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_question_reports_created_at ON question_reports(created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_question_reports_user_question ON question_reports(user_id, question_id, created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_exam_sets_exam_position ON exam_sets(exam_id, position, set_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_premium_plans_active_period ON premium_plans(is_active, billing_period, created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_telegram_link_tokens_user_created ON telegram_link_tokens(website_user_id, created_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_telegram_link_tokens_expires_at ON telegram_link_tokens(expires_at)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_telegram_account_links_telegram_user ON telegram_account_links(telegram_user_id)"
            )
            self._backfill_exam_set_positions(conn)
        self._initialized = True

    @contextmanager
    def connection(self):
        if self.is_sqlite:
            conn = self._open_sqlite_connection()
        else:
            from psycopg import connect
            from psycopg.rows import dict_row

            connection_kwargs = self._postgres_connect_kwargs()
            logger.info(
                "Opening postgres connection | host=%s port=%s",
                DATABASE_HOST or "unknown",
                DATABASE_PORT or 5432,
            )
            raw_connection = connect(**connection_kwargs, row_factory=dict_row)
            conn = PostgresConnectionAdapter(raw_connection)

        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _postgres_connect_kwargs(self) -> dict[str, object]:
        postgres_config = POSTGRES_CONFIG or {}
        connection_kwargs: dict[str, object] = {}

        for key in ("host", "port", "dbname", "user", "password"):
            value = postgres_config.get(key)
            if value not in (None, ""):
                connection_kwargs[key] = value

        for key, value in dict(postgres_config.get("options") or {}).items():
            if value not in (None, ""):
                connection_kwargs[key] = value

        if not connection_kwargs:
            connection_kwargs["conninfo"] = self.dsn

        connection_kwargs.setdefault("client_encoding", "utf8")
        return connection_kwargs

    def table_exists(self, table_name: str) -> bool:
        with self.connection() as conn:
            if self.is_sqlite:
                row = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
                    (table_name,),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT table_name
                    FROM information_schema.tables
                    WHERE table_schema = 'public' AND table_name = %s
                    """.replace("%s", "?"),
                    (table_name,),
                ).fetchone()
        return bool(row)

    def tables_exist(self, table_names: set[str]) -> bool:
        with self.connection() as conn:
            placeholders = ", ".join("?" for _ in table_names)
            if self.is_sqlite:
                query = (
                    "SELECT name FROM sqlite_master "
                    f"WHERE type = 'table' AND name IN ({placeholders})"
                )
            else:
                query = (
                    "SELECT table_name AS name FROM information_schema.tables "
                    f"WHERE table_schema = 'public' AND table_name IN ({placeholders})"
                )
            rows = conn.execute(query, tuple(table_names)).fetchall()
        return {row["name"] for row in rows} == set(table_names)

    def users_table_has_integer_primary_key(self, conn) -> bool:
        if self.is_sqlite:
            schema_rows = conn.execute("PRAGMA table_info(users)").fetchall()
            for row in schema_rows:
                if row["name"] == "user_id" and int(row["pk"] or 0) == 1:
                    return str(row["type"] or "").strip().upper() == "INTEGER"
            return False

        details = conn.execute(
            """
            SELECT data_type, is_identity
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'users' AND column_name = 'user_id'
            """,
        ).fetchone()
        if not details:
            return False
        return str(details["data_type"]).lower() in {"integer", "bigint"} and str(details["is_identity"]).upper() == "YES"

    def _sqlite_connection_candidates(self) -> list[str]:
        configured = str(self.dsn)
        fallback = str((DATA_DIR / "quiz_bot_v2.db").resolve())
        candidates: list[str] = []
        for candidate in (configured, fallback):
            if candidate and candidate not in candidates:
                candidates.append(candidate)
        return candidates

    def _open_sqlite_connection(self):
        last_error = None
        for candidate in self._sqlite_connection_candidates():
            try:
                Path(candidate).parent.mkdir(parents=True, exist_ok=True)
                conn = sqlite3.connect(candidate, timeout=30)
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA foreign_keys = ON")
                conn.execute("PRAGMA busy_timeout=30000")
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA temp_store=MEMORY")
                if str(candidate) != str(self.dsn):
                    logger.warning("SQLite fallback activated | configured_dsn=%s fallback_dsn=%s", self.dsn, candidate)
                    self.dsn = str(candidate)
                return conn
            except sqlite3.OperationalError as exc:
                last_error = exc
                logger.warning("SQLite open failed | dsn=%s error=%s", candidate, exc)
        if last_error is not None:
            raise last_error
        raise sqlite3.OperationalError("unable to open database file")

    def _ensure_column(self, conn, table_name: str, column_name: str, definition: str):
        if self.is_sqlite:
            columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}
            if column_name not in columns:
                conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}")
            return

        row = conn.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = ? AND column_name = ?
            """,
            (table_name, column_name),
        ).fetchone()
        if not row:
            conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}")

    def _first_word_sql(self, value_expression: str) -> str:
        if self.is_sqlite:
            return (
                "CASE "
                f"WHEN {value_expression} = '' THEN NULL "
                f"WHEN instr({value_expression}, ' ') > 0 THEN substr({value_expression}, 1, instr({value_expression}, ' ') - 1) "
                f"ELSE {value_expression} "
                "END"
            )

        return (
            "CASE "
            f"WHEN {value_expression} = '' THEN NULL "
            f"WHEN POSITION(' ' IN {value_expression}) > 0 THEN substring({value_expression} FROM 1 FOR POSITION(' ' IN {value_expression}) - 1) "
            f"ELSE {value_expression} "
            "END"
        )

    def _sync_user_role_columns(self, conn):
        self._ensure_column(conn, "users", "user_role", "TEXT NOT NULL DEFAULT 'user'")
        self._ensure_column(conn, "users", "role", "TEXT NOT NULL DEFAULT 'user'")
        conn.execute(
            """
            UPDATE users
            SET role = COALESCE(
                NULLIF(role, ''),
                NULLIF(user_role, ''),
                CASE WHEN COALESCE(is_admin, 0) = 1 THEN 'admin' ELSE 'user' END
            )
            WHERE COALESCE(NULLIF(role, ''), '') = ''
            """
        )
        conn.execute(
            """
            UPDATE users
            SET user_role = COALESCE(
                NULLIF(user_role, ''),
                NULLIF(role, ''),
                CASE WHEN COALESCE(is_admin, 0) = 1 THEN 'admin' ELSE 'user' END
            )
            WHERE COALESCE(NULLIF(user_role, ''), '') = ''
            """
        )

    def _ensure_user_activity_logs_table(self, conn):
        if self.is_sqlite:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS user_activity_logs (
                    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    action TEXT NOT NULL,
                    username TEXT,
                    email TEXT,
                    phone_number TEXT,
                    ip_address TEXT,
                    user_agent TEXT,
                    details TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
                )
                """
            )
        else:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS user_activity_logs (
                    log_id SERIAL PRIMARY KEY,
                    user_id BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    action TEXT NOT NULL,
                    username TEXT,
                    email TEXT,
                    phone_number TEXT,
                    ip_address TEXT,
                    user_agent TEXT,
                    details TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )

        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_user_activity_logs_user_created ON user_activity_logs(user_id, created_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_user_activity_logs_action_created ON user_activity_logs(action, created_at DESC)"
        )

    def _initialize_postgres(self, conn):
        for statement in self._postgres_schema_statements():
            conn.execute(statement)

    def _postgres_schema_statements(self) -> list[str]:
        return [
            """
            CREATE TABLE IF NOT EXISTS categories (
                category_id SERIAL PRIMARY KEY,
                name TEXT NOT NULL UNIQUE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS sub_exams (
                sub_exam_id SERIAL PRIMARY KEY,
                name TEXT NOT NULL,
                category_id INTEGER NOT NULL REFERENCES categories(category_id) ON DELETE CASCADE,
                UNIQUE (category_id, name)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id BIGSERIAL PRIMARY KEY,
                username TEXT,
                login_identifier TEXT,
                email TEXT,
                phone_number TEXT,
                password_hash TEXT,
                user_role TEXT NOT NULL DEFAULT 'user',
                full_name TEXT NOT NULL,
                website_name TEXT,
                telegram_first_name TEXT,
                telegram_username TEXT,
                telegram_full_name TEXT,
                is_admin INTEGER NOT NULL DEFAULT 0,
                is_premium INTEGER NOT NULL DEFAULT 0,
                premium_expires_at TEXT,
                daily_question_date TEXT,
                daily_question_count INTEGER NOT NULL DEFAULT 0,
                pdf_generation_count INTEGER NOT NULL DEFAULT 0,
                quiz_played INTEGER NOT NULL DEFAULT 0,
                correct_answers INTEGER NOT NULL DEFAULT 0,
                wrong_answers INTEGER NOT NULL DEFAULT 0,
                score DOUBLE PRECISION NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS exams (
                exam_id SERIAL PRIMARY KEY,
                title TEXT NOT NULL UNIQUE,
                sub_exam_id INTEGER UNIQUE REFERENCES sub_exams(sub_exam_id) ON DELETE CASCADE,
                description TEXT,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS exam_sets (
                set_id SERIAL PRIMARY KEY,
                exam_id INTEGER NOT NULL REFERENCES exams(exam_id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                description TEXT,
                is_premium_locked INTEGER NOT NULL DEFAULT 0,
                position INTEGER,
                created_at TEXT NOT NULL,
                UNIQUE (exam_id, title)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS questions (
                question_id SERIAL PRIMARY KEY,
                exam_id INTEGER NOT NULL REFERENCES exams(exam_id) ON DELETE CASCADE,
                set_id INTEGER NOT NULL REFERENCES exam_sets(set_id) ON DELETE CASCADE,
                question_text TEXT NOT NULL,
                option_a TEXT NOT NULL,
                option_b TEXT NOT NULL,
                option_c TEXT NOT NULL,
                option_d TEXT NOT NULL,
                correct_option TEXT NOT NULL,
                explanation TEXT,
                image_path TEXT,
                time_limit INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS notifications (
                notification_id SERIAL PRIMARY KEY,
                message TEXT NOT NULL,
                kind TEXT NOT NULL,
                day_of_week INTEGER,
                send_time TEXT,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                last_sent_at TEXT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS payment_orders (
                order_id TEXT PRIMARY KEY,
                user_id BIGINT NOT NULL,
                plan_type TEXT NOT NULL,
                amount INTEGER NOT NULL,
                currency TEXT NOT NULL,
                status TEXT NOT NULL,
                payment_id TEXT,
                callback_verified INTEGER NOT NULL DEFAULT 0,
                webhook_verified INTEGER NOT NULL DEFAULT 0,
                callback_status TEXT NOT NULL DEFAULT 'pending',
                webhook_status TEXT NOT NULL DEFAULT 'pending',
                failure_reason TEXT,
                last_error TEXT,
                raw_callback_data TEXT,
                webhook_event_type TEXT,
                error_reason TEXT,
                checkout_opened_at TEXT,
                payment_submitted_at TEXT,
                callback_received_at TEXT,
                webhook_received_at TEXT,
                premium_activated_at TEXT,
                payment_url TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS payments (
                payment_id TEXT PRIMARY KEY,
                order_id TEXT,
                user_id BIGINT NOT NULL,
                plan_type TEXT NOT NULL,
                amount INTEGER NOT NULL,
                currency TEXT NOT NULL,
                status TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                expiry_date TEXT NOT NULL,
                raw_payload TEXT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS processed_webhooks (
                event_id TEXT PRIMARY KEY,
                payment_id TEXT,
                order_id TEXT,
                received_at TEXT NOT NULL,
                last_seen_at TEXT,
                duplicate_count INTEGER NOT NULL DEFAULT 0
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS premium_plans (
                plan_id SERIAL PRIMARY KEY,
                plan_key TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                price INTEGER NOT NULL,
                duration_days INTEGER NOT NULL,
                billing_period TEXT NOT NULL,
                benefits TEXT,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS quiz_attempts (
                attempt_id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                set_id INTEGER NOT NULL,
                requested_count INTEGER NOT NULL,
                correct_count INTEGER NOT NULL DEFAULT 0,
                wrong_count INTEGER NOT NULL DEFAULT 0,
                skipped_count INTEGER NOT NULL DEFAULT 0,
                ended_reason TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS question_reports (
                report_id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                question_id INTEGER NOT NULL REFERENCES questions(question_id) ON DELETE CASCADE,
                set_id INTEGER NOT NULL REFERENCES exam_sets(set_id) ON DELETE CASCADE,
                reason TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS support_messages (
                support_id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL,
                username TEXT,
                full_name TEXT,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                admin_reply TEXT,
                replied_at TEXT,
                admin_chat_id BIGINT,
                admin_message_id BIGINT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS password_reset_requests (
                reset_id TEXT PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                email TEXT NOT NULL,
                otp_hash TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                requested_ip TEXT,
                otp_verified_at TEXT,
                used_at TEXT,
                reset_token_hash TEXT,
                reset_expires_at TEXT,
                password_reset_at TEXT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS telegram_link_tokens (
                token_id TEXT PRIMARY KEY,
                website_user_id BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                token_hash TEXT NOT NULL UNIQUE,
                expires_at TEXT NOT NULL,
                allow_relink INTEGER NOT NULL DEFAULT 0,
                used_at TEXT,
                consumed_by_telegram_user_id BIGINT,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS telegram_account_links (
                website_user_id BIGINT NOT NULL UNIQUE REFERENCES users(user_id) ON DELETE CASCADE,
                telegram_user_id BIGINT NOT NULL UNIQUE,
                telegram_username TEXT,
                telegram_first_name TEXT,
                telegram_full_name TEXT,
                phone_number TEXT,
                linked_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (website_user_id, telegram_user_id)
            )
            """,
        ]
        for statement in statements:
            conn.execute(statement)

    def _sqlite_schema(self) -> str:
        return """
        PRAGMA foreign_keys = ON;

        CREATE TABLE IF NOT EXISTS categories (
            category_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS sub_exams (
            sub_exam_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category_id INTEGER NOT NULL,
            UNIQUE (category_id, name),
            FOREIGN KEY (category_id) REFERENCES categories(category_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            login_identifier TEXT,
            email TEXT,
            phone_number TEXT,
            password_hash TEXT,
            user_role TEXT NOT NULL DEFAULT 'user',
            full_name TEXT NOT NULL,
            website_name TEXT,
            telegram_first_name TEXT,
            telegram_username TEXT,
            telegram_full_name TEXT,
            is_admin INTEGER NOT NULL DEFAULT 0,
            is_premium INTEGER NOT NULL DEFAULT 0,
            premium_expires_at TEXT,
            daily_question_date TEXT,
            daily_question_count INTEGER NOT NULL DEFAULT 0,
            pdf_generation_count INTEGER NOT NULL DEFAULT 0,
            quiz_played INTEGER NOT NULL DEFAULT 0,
            correct_answers INTEGER NOT NULL DEFAULT 0,
            wrong_answers INTEGER NOT NULL DEFAULT 0,
            score REAL NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS exams (
            exam_id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL UNIQUE,
            sub_exam_id INTEGER UNIQUE,
            description TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (sub_exam_id) REFERENCES sub_exams(sub_exam_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS exam_sets (
            set_id INTEGER PRIMARY KEY AUTOINCREMENT,
            exam_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            is_premium_locked INTEGER NOT NULL DEFAULT 0,
            position INTEGER,
            created_at TEXT NOT NULL,
            UNIQUE (exam_id, title),
            FOREIGN KEY (exam_id) REFERENCES exams(exam_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS questions (
            question_id INTEGER PRIMARY KEY AUTOINCREMENT,
            exam_id INTEGER NOT NULL,
            set_id INTEGER NOT NULL,
            question_text TEXT NOT NULL,
            option_a TEXT NOT NULL,
            option_b TEXT NOT NULL,
            option_c TEXT NOT NULL,
            option_d TEXT NOT NULL,
            correct_option TEXT NOT NULL,
            explanation TEXT,
            image_path TEXT,
            time_limit INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (exam_id) REFERENCES exams(exam_id) ON DELETE CASCADE,
            FOREIGN KEY (set_id) REFERENCES exam_sets(set_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS notifications (
            notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
            message TEXT NOT NULL,
            kind TEXT NOT NULL,
            day_of_week INTEGER,
            send_time TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            last_sent_at TEXT
        );

        CREATE TABLE IF NOT EXISTS payment_orders (
            order_id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            plan_type TEXT NOT NULL,
            amount INTEGER NOT NULL,
            currency TEXT NOT NULL,
            status TEXT NOT NULL,
            payment_id TEXT,
            callback_verified INTEGER NOT NULL DEFAULT 0,
            webhook_verified INTEGER NOT NULL DEFAULT 0,
            callback_status TEXT NOT NULL DEFAULT 'pending',
            webhook_status TEXT NOT NULL DEFAULT 'pending',
            failure_reason TEXT,
            last_error TEXT,
            raw_callback_data TEXT,
            webhook_event_type TEXT,
            error_reason TEXT,
            checkout_opened_at TEXT,
            payment_submitted_at TEXT,
            callback_received_at TEXT,
            webhook_received_at TEXT,
            premium_activated_at TEXT,
            payment_url TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS payments (
            payment_id TEXT PRIMARY KEY,
            order_id TEXT,
            user_id INTEGER NOT NULL,
            plan_type TEXT NOT NULL,
            amount INTEGER NOT NULL,
            currency TEXT NOT NULL,
            status TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            expiry_date TEXT NOT NULL,
            raw_payload TEXT
        );

        CREATE TABLE IF NOT EXISTS processed_webhooks (
            event_id TEXT PRIMARY KEY,
            payment_id TEXT,
            order_id TEXT,
            received_at TEXT NOT NULL,
            last_seen_at TEXT,
            duplicate_count INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS premium_plans (
            plan_id INTEGER PRIMARY KEY AUTOINCREMENT,
            plan_key TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            price INTEGER NOT NULL,
            duration_days INTEGER NOT NULL,
            billing_period TEXT NOT NULL,
            benefits TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS quiz_attempts (
            attempt_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            set_id INTEGER NOT NULL,
            requested_count INTEGER NOT NULL,
            correct_count INTEGER NOT NULL DEFAULT 0,
            wrong_count INTEGER NOT NULL DEFAULT 0,
            skipped_count INTEGER NOT NULL DEFAULT 0,
            ended_reason TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS question_reports (
            report_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            question_id INTEGER NOT NULL,
            set_id INTEGER NOT NULL,
            reason TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
            FOREIGN KEY (question_id) REFERENCES questions(question_id) ON DELETE CASCADE,
            FOREIGN KEY (set_id) REFERENCES exam_sets(set_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS support_messages (
            support_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            username TEXT,
            full_name TEXT,
            message TEXT NOT NULL,
            created_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            admin_reply TEXT,
            replied_at TEXT,
            admin_chat_id INTEGER,
            admin_message_id INTEGER
        );

        CREATE TABLE IF NOT EXISTS password_reset_requests (
            reset_id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            email TEXT NOT NULL,
            otp_hash TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            requested_ip TEXT,
            otp_verified_at TEXT,
            used_at TEXT,
            reset_token_hash TEXT,
            reset_expires_at TEXT,
            password_reset_at TEXT,
            FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS telegram_link_tokens (
            token_id TEXT PRIMARY KEY,
            website_user_id INTEGER NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            expires_at TEXT NOT NULL,
            allow_relink INTEGER NOT NULL DEFAULT 0,
            used_at TEXT,
            consumed_by_telegram_user_id INTEGER,
            created_at TEXT NOT NULL,
            FOREIGN KEY (website_user_id) REFERENCES users(user_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS telegram_account_links (
            website_user_id INTEGER NOT NULL UNIQUE,
            telegram_user_id INTEGER NOT NULL UNIQUE,
            telegram_username TEXT,
            telegram_first_name TEXT,
            telegram_full_name TEXT,
            phone_number TEXT,
            linked_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (website_user_id, telegram_user_id),
            FOREIGN KEY (website_user_id) REFERENCES users(user_id) ON DELETE CASCADE
        );
        """

    def _ensure_exam_hierarchy_tables(self, conn):
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS categories (
                category_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sub_exams (
                sub_exam_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                category_id INTEGER NOT NULL,
                UNIQUE (category_id, name),
                FOREIGN KEY (category_id) REFERENCES categories(category_id) ON DELETE CASCADE
            )
            """
        )
        self._ensure_column(conn, "exams", "sub_exam_id", "INTEGER")
        self._backfill_exam_hierarchy(conn)

    def _backfill_exam_hierarchy(self, conn):
        unmapped_rows = conn.execute(
            """
            SELECT exam_id, title
            FROM exams
            WHERE COALESCE(sub_exam_id, 0) = 0
            ORDER BY exam_id
            """
        ).fetchall()
        if not unmapped_rows:
            return

        category_row = conn.execute(
            "SELECT category_id FROM categories WHERE name = ?",
            ("Uncategorized",),
        ).fetchone()
        if category_row:
            category_id = int(category_row["category_id"])
        else:
            category_id = int(
                conn.execute(
                    "INSERT INTO categories (name) VALUES (?)",
                    ("Uncategorized",),
                ).lastrowid
            )

        for row in unmapped_rows:
            sub_exam_id = int(
                conn.execute(
                    "INSERT INTO sub_exams (name, category_id) VALUES (?, ?)",
                    (row["title"], category_id),
                ).lastrowid
            )
            conn.execute(
                "UPDATE exams SET sub_exam_id = ? WHERE exam_id = ?",
                (sub_exam_id, row["exam_id"]),
            )


    def _backfill_exam_set_positions(self, conn):
        rows = conn.execute(
            """
            SELECT set_id, exam_id
            FROM exam_sets
            ORDER BY exam_id, COALESCE(position, 0), created_at, set_id
            """
        ).fetchall()
        position_by_exam: dict[int, int] = {}
        for row in rows:
            exam_id = int(row["exam_id"])
            position_by_exam[exam_id] = position_by_exam.get(exam_id, 0) + 1
            conn.execute(
                "UPDATE exam_sets SET position = ? WHERE set_id = ? AND COALESCE(position, 0) <> ?",
                (position_by_exam[exam_id], row["set_id"], position_by_exam[exam_id]),
            )


database = Database(DATABASE_BACKEND, DATABASE_DSN)










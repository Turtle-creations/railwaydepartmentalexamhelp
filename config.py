import os
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse


def _read_bool_env(name: str, default: bool = False) -> bool:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


def _normalize_database_url(raw_value: str) -> str:
    normalized = (raw_value or "").strip()
    if normalized.startswith("postgres://"):
        return "postgresql://" + normalized[len("postgres://"):]
    return normalized


def _build_postgres_config(database_url: str) -> dict[str, object]:
    parsed = urlparse(database_url)
    query_values = {key: values[-1] for key, values in parse_qs(parsed.query, keep_blank_values=True).items() if values}
    return {
        "scheme": parsed.scheme,
        "host": parsed.hostname or "",
        "port": parsed.port or 5432,
        "dbname": unquote(parsed.path.lstrip("/")) if parsed.path else "",
        "user": unquote(parsed.username) if parsed.username else "",
        "password": unquote(parsed.password) if parsed.password else "",
        "options": query_values,
    }


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
IMAGE_DIR = DATA_DIR / "images"
APP_ENV = (os.getenv("APP_ENV") or os.getenv("FLASK_ENV") or "development").strip().lower()
DATABASE_URL = _normalize_database_url(os.getenv("DATABASE_URL") or "")
_db_path_env = (os.getenv("DB_PATH") or "").strip()
_legacy_shared_database_env = (os.getenv("QUIZPATHSHALA_SHARED_DB") or "").strip()
_legacy_shared_data_dir_env = (os.getenv("QUIZPATHSHALA_SHARED_DATA_DIR") or "").strip()
_sibling_bot_database = (BASE_DIR.parent / "quiz_bot" / "data" / "quiz_bot_v2.db").resolve()

if DATABASE_URL:
    DATABASE_BACKEND = "postgres"
    DATABASE_PATH = None
    DATABASE_DSN = DATABASE_URL
    POSTGRES_CONFIG = _build_postgres_config(DATABASE_DSN)
    DATABASE_HOST = str(POSTGRES_CONFIG["host"] or "")
    DATABASE_PORT = int(POSTGRES_CONFIG["port"] or 5432)
else:
    DATABASE_BACKEND = "sqlite"
    if _db_path_env:
        DATABASE_PATH = Path(_db_path_env).expanduser().resolve()
    elif _legacy_shared_database_env:
        DATABASE_PATH = Path(_legacy_shared_database_env).expanduser().resolve()
    elif _legacy_shared_data_dir_env:
        DATABASE_PATH = Path(_legacy_shared_data_dir_env).expanduser().resolve() / "quiz_bot_v2.db"
    elif APP_ENV != "production" and _sibling_bot_database.exists():
        DATABASE_PATH = _sibling_bot_database
    else:
        DATABASE_PATH = DATA_DIR / "quiz_bot_v2.db"
    DATABASE_DSN = str(DATABASE_PATH)
    POSTGRES_CONFIG = None
    DATABASE_HOST = ""
    DATABASE_PORT = None
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
SECRET_KEY = (os.getenv("SECRET_KEY") or "quizpathshala-web-secret").strip()
PORT = int(os.getenv("PORT", "10000"))
DEFAULT_QUESTION_TIME = int(os.getenv("DEFAULT_QUESTION_TIME", "20"))
FREE_DAILY_QUESTION_LIMIT = int(os.getenv("FREE_DAILY_QUESTION_LIMIT", "10"))

SITE_NAME = "Railway Departmental Exam Help"
SITE_TAGLINE = "Practice smart for railway departmental promotion exams"
BOT_URL = os.getenv("BOT_URL", "https://t.me/railwaydepartmentalexamhelp_bot")
BOT_USERNAME = os.getenv("BOT_USERNAME", "railwaydepartmentalexamhelp_bot")
SUPPORT_EMAIL = os.getenv("SUPPORT_EMAIL", "")
SUPPORT_TELEGRAM = os.getenv("SUPPORT_TELEGRAM", "https://t.me/railwaydepartmentalexamhelp_bot")
SUPPORT_HOURS = os.getenv("SUPPORT_HOURS", "Monday to Saturday, 10:00 AM to 7:00 PM IST")
CANONICAL_URL = os.getenv("CANONICAL_URL", "").rstrip("/")
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", CANONICAL_URL or "")
TELEGRAM_LINK_TOKEN_TTL_MINUTES = 10

PAYMENT_MODE = (os.getenv("PAYMENT_MODE") or "disabled").strip().lower()
PAYMENT_LIVE_ENABLED = os.getenv("PAYMENT_LIVE_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}
RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")
PAYMENT_WEBHOOK_SECRET = (
    os.getenv("PAYMENT_WEBHOOK_SECRET")
    or os.getenv("RAZORPAY_WEBHOOK_SECRET")
    or ""
)
RAZORPAY_WEBHOOK_SECRET = PAYMENT_WEBHOOK_SECRET

ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
ADMIN_LOGIN_IDENTIFIER = os.getenv("ADMIN_LOGIN_IDENTIFIER", "admin")
SUPER_ADMIN_EMAIL = os.getenv("SUPER_ADMIN_EMAIL", "kr.amitsoren@gmail.com").strip().lower()
SUPER_ADMIN_PASSWORD = os.getenv("SUPER_ADMIN_PASSWORD", "")
SUPER_ADMIN_NAME = os.getenv("SUPER_ADMIN_NAME", "Railway Departmental Exam Help Super Admin")
DEMO_USER_LOGIN = os.getenv("DEMO_USER_LOGIN", "")
DEMO_USER_PASSWORD = os.getenv("DEMO_USER_PASSWORD", "")
DEMO_USER_NAME = os.getenv("DEMO_USER_NAME", "Railway Exam Learner")
SUPREME_ADMIN_ID = int(os.getenv("SUPREME_ADMIN_ID", "1341448466"))
ADMINS = {
    int(item.strip())
    for item in os.getenv("ADMINS", "").split(",")
    if item.strip().isdigit()
}

PASSWORD_RESET_LOCAL_DEV_OTP = _read_bool_env("PASSWORD_RESET_LOCAL_DEV_OTP", APP_ENV != "production")
PASSWORD_RESET_OTP_TTL_MINUTES = max(5, min(int(os.getenv("PASSWORD_RESET_OTP_TTL_MINUTES", "10")), 10))
BREVO_API_KEY = (os.getenv("BREVO_API_KEY") or "").strip()
BREVO_API_URL = (os.getenv("BREVO_API_URL") or "https://api.brevo.com/v3/smtp/email").strip()
SMTP_PROVIDER = (os.getenv("SMTP_PROVIDER") or os.getenv("MAIL_PROVIDER") or "").strip().lower()
SMTP_HOST = (
    os.getenv("SMTP_HOST")
    or os.getenv("SMTP_SERVER")
    or os.getenv("MAIL_HOST")
    or os.getenv("MAIL_SERVER")
    or ("smtp.gmail.com" if SMTP_PROVIDER == "gmail" else "")
    or ("smtp-relay.brevo.com" if SMTP_PROVIDER == "brevo" else "")
    or ("smtp.sendgrid.net" if SMTP_PROVIDER == "sendgrid" else "")
).strip()
SMTP_PORT = int(
    os.getenv("SMTP_PORT")
    or os.getenv("MAIL_PORT")
    or ("465" if _read_bool_env("SMTP_USE_SSL", _read_bool_env("MAIL_USE_SSL", False)) else "")
    or "587"
)
SMTP_USERNAME = (
    os.getenv("SMTP_USERNAME")
    or os.getenv("MAIL_USERNAME")
    or os.getenv("BREVO_SMTP_LOGIN")
    or os.getenv("SENDGRID_SMTP_USERNAME")
    or ("apikey" if SMTP_PROVIDER == "sendgrid" else "")
).strip()
SMTP_PASSWORD = (
    os.getenv("SMTP_PASSWORD")
    or os.getenv("MAIL_PASSWORD")
    or os.getenv("BREVO_SMTP_KEY")
    or os.getenv("SENDGRID_API_KEY")
    or os.getenv("SENDGRID_SMTP_PASSWORD")
    or ""
)
SMTP_FROM_EMAIL = (os.getenv("SMTP_FROM_EMAIL") or os.getenv("MAIL_DEFAULT_SENDER") or SUPPORT_EMAIL or SMTP_USERNAME).strip()
SMTP_USE_TLS = _read_bool_env("SMTP_USE_TLS", _read_bool_env("MAIL_USE_TLS", True))
SMTP_USE_SSL = _read_bool_env("SMTP_USE_SSL", _read_bool_env("MAIL_USE_SSL", False))

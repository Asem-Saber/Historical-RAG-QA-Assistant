import logging
import os
import sys
from pathlib import Path
from typing import Any, Union
from urllib.parse import quote

import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]

load_dotenv(PROJECT_ROOT / ".env", override=False)

CONFIG_PATH = Path(os.getenv("CONFIG_PATH") or PROJECT_ROOT / "config" / "config.yml")


def resolve_path(path_str: Union[str, Path]) -> Path:
    p = Path(path_str)
    return p if p.is_absolute() else PROJECT_ROOT / p


def load_yaml_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found at: {path}")

    with open(path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}
    return config


CONFIG = load_yaml_config()


def get_setting(name: str, default: Any = None) -> Any:
    value = os.getenv(name)
    if value:
        return value
    value = CONFIG.get("environment", {}).get(name)
    return value if value not in (None, "") else default


def compose_environment() -> dict[str, str]:
    values = {name: str(value) for name, value in CONFIG.get("environment", {}).items()
              if value is not None}
    return {**values, **os.environ}


_env = get_setting


def _flag(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")

PATHS_CONFIG = CONFIG.get("paths", {})
DATABASE_CONFIG = CONFIG.get("database", {})
QDRANT_CONFIG = CONFIG.get("qdrant", {})
EMBEDDING_CONFIG = CONFIG.get("embedding", {})
TEMPORAL_CONFIG = CONFIG.get("temporal", {})
INGESTION_CONFIG = CONFIG.get("ingestion", {})
LLM_CONFIG = CONFIG.get("llm", {})
RETRIEVAL_CONFIG = CONFIG.get("retrieval", {})
AUTH_CONFIG = CONFIG.get("auth", {})
LIMITS_CONFIG = CONFIG.get("limits", {})
HEALTH_CONFIG = CONFIG.get("health", {})
API_CONFIG = CONFIG.get("api", {})
TRACING_CONFIG = CONFIG.get("tracing", {})
REDIS_CONFIG = CONFIG.get("redis", {})


LOG_FILE = resolve_path(PATHS_CONFIG.get("log_file", "logs/quire.log"))
LOG_DIR = LOG_FILE.parent


DB_HOST = _env("POSTGRES_HOST", DATABASE_CONFIG.get("host", "127.0.0.1"))
DB_PORT = int(_env("POSTGRES_PORT", DATABASE_CONFIG.get("port", 5432)))
DB_NAME = _env("POSTGRES_DB", DATABASE_CONFIG.get("database", "rag_platform"))
DB_USER = _env("POSTGRES_USER", DATABASE_CONFIG.get("user", "rag_user"))
DB_PASSWORD = _env("POSTGRES_PASSWORD", DATABASE_CONFIG.get("password", "")) or ""

DATABASE_URL = (
    f"postgresql+psycopg://{quote(DB_USER, safe='')}:{quote(DB_PASSWORD, safe='')}"
    f"@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)
DATABASE_DSN = DATABASE_URL.replace("+psycopg", "")
DB_CONNECT_TIMEOUT = int(DATABASE_CONFIG.get("connect_timeout", 5))


REDIS_HOST = _env("REDIS_HOST", REDIS_CONFIG.get("host", "127.0.0.1"))
REDIS_PORT = int(_env("REDIS_PORT", REDIS_CONFIG.get("port", 6379)))
REDIS_DB = int(_env("REDIS_DB", REDIS_CONFIG.get("db", 0)))
REDIS_PASSWORD = _env("REDIS_PASSWORD", REDIS_CONFIG.get("password", "")) or ""
REDIS_SOCKET_TIMEOUT = float(REDIS_CONFIG.get("socket_timeout", 2))
REDIS_CONNECT_TIMEOUT = float(REDIS_CONFIG.get("connect_timeout", 2))


QDRANT_URL = _env("QDRANT_URL", QDRANT_CONFIG.get("url", "http://localhost:6333"))
QDRANT_COLLECTION = _env("QDRANT_COLLECTION", QDRANT_CONFIG.get("collection", "documents"))

EMBEDDING_MODEL = _env("EMBEDDING_MODEL", EMBEDDING_CONFIG.get("model") or "embedding")
EMBEDDING_DIM = int(EMBEDDING_CONFIG.get("dim", 1024))
EMBEDDING_BATCH_SIZE = int(EMBEDDING_CONFIG.get("batch_size", 96))
EMBEDDING_TIMEOUT = float(EMBEDDING_CONFIG.get("timeout", 120))
EMBEDDING_MAX_RETRIES = int(EMBEDDING_CONFIG.get("max_retries", 3))
SPARSE_MODEL = str(EMBEDDING_CONFIG.get("sparse_model", "Qdrant/bm25"))


TEMPORAL_HOST = _env("TEMPORAL_HOST", TEMPORAL_CONFIG.get("host", "127.0.0.1"))
TEMPORAL_PORT = int(_env("TEMPORAL_PORT", TEMPORAL_CONFIG.get("port", 7233)))
TEMPORAL_ADDRESS = f"{TEMPORAL_HOST}:{TEMPORAL_PORT}"
TEMPORAL_TASK_QUEUE = _env(
    "TEMPORAL_TASK_QUEUE", TEMPORAL_CONFIG.get("task_queue", "document-ingestion-queue")
)
MAX_CONCURRENT_ACTIVITIES = int(TEMPORAL_CONFIG.get("max_concurrent_activities", 2))
MAX_CONCURRENT_WORKFLOW_TASKS = int(TEMPORAL_CONFIG.get("max_concurrent_workflow_tasks", 20))
HEARTBEAT_SECONDS = int(TEMPORAL_CONFIG.get("heartbeat_seconds", 15))


S3_ACCESS_KEY = _env("SEAWEEDFS_ACCESS_KEY", "")
S3_SECRET_KEY = _env("SEAWEEDFS_SECRET_KEY", "")
S3_ENDPOINT_URL = _env("SEAWEEDFS_ENDPOINT_URL", "http://localhost:8333")
S3_BUCKET = _env("SEAWEEDFS_BUCKET", "rag-uploads")
S3_REGION = _env("SEAWEEDFS_REGION", "us-east-1")


MAX_UPLOAD_BYTES = int(_env("MAX_UPLOAD_BYTES", INGESTION_CONFIG.get("max_upload_bytes", 104857600)))
MAX_PDF_PAGES = int(_env("MAX_PDF_PAGES", INGESTION_CONFIG.get("max_pdf_pages", 1000)))
PAGE_BATCH_SIZE = int(_env("PAGE_BATCH_SIZE", INGESTION_CONFIG.get("page_batch_size", 50)))

TABLE_MODE = str(INGESTION_CONFIG.get("table_mode", "accurate")).lower()
IMAGES_SCALE = float(INGESTION_CONFIG.get("images_scale", 2.0))
DO_OCR = bool(INGESTION_CONFIG.get("do_ocr", False))
DESCRIBE_PICTURES = bool(INGESTION_CONFIG.get("describe_pictures", True))
DO_FORMULA_ENRICHMENT = bool(INGESTION_CONFIG.get("do_formula_enrichment", True))

RTL_CHAR_RATIO = float(INGESTION_CONFIG.get("rtl_char_ratio", 0.30))
RTL_TABLE_STRUCTURE = bool(INGESTION_CONFIG.get("rtl_table_structure", False))

CHUNK_TOKENS = int(INGESTION_CONFIG.get("chunk_tokens", 1000))
CHUNK_OVERLAP_TOKENS = int(INGESTION_CONFIG.get("chunk_overlap_tokens", 150))
MIN_CHUNK_CHARS = int(INGESTION_CONFIG.get("min_chunk_chars", 40))
TOKENIZER = str(INGESTION_CONFIG.get("tokenizer", "cl100k_base"))

if CHUNK_OVERLAP_TOKENS >= CHUNK_TOKENS:
    raise ValueError("ingestion.chunk_overlap_tokens must be smaller than chunk_tokens")

VISION_MODEL = _env("VISION_MODEL", INGESTION_CONFIG.get("vision_model") or "vision")
VISION_TIMEOUT = float(INGESTION_CONFIG.get("vision_timeout", 90))
VISION_CONCURRENCY = int(INGESTION_CONFIG.get("vision_concurrency", 4))
VISION_BATCH_SIZE = int(INGESTION_CONFIG.get("vision_batch_size", 8))
PICTURE_AREA_THRESHOLD = float(INGESTION_CONFIG.get("picture_area_threshold", 0.01))

LLM_API_KEY = _env("LITELLM_MASTER_KEY", "")
LLM_BASE_URL = _env("BASE_URL", "https://openrouter.ai/api/v1")

TRACING_ENABLED = bool(TRACING_CONFIG.get("enabled", True))
TRACING_ENVIRONMENT = str(TRACING_CONFIG.get("environment", "local"))
TRACING_FLUSH_INTERVAL = float(TRACING_CONFIG.get("flush_interval", 5))
LANGFUSE_PUBLIC_KEY = _env("LANGFUSE_PUBLIC_KEY", "")
LANGFUSE_SECRET_KEY = _env("LANGFUSE_SECRET_KEY", "")
LANGFUSE_BASE_URL = _env(
    "LANGFUSE_BASE_URL", TRACING_CONFIG.get("base_url", "http://localhost:3001")
)


def setup_logging(log_file: Union[str, Path, None] = LOG_FILE, console: bool = False,
                  level: Union[int, str] = logging.INFO) -> None:

    handlers: list[logging.Handler] = []
    if log_file:
        path = Path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(path, encoding="utf-8"))
    if console or not handlers:
        handlers.append(logging.StreamHandler(sys.stdout))

    formatter = logging.Formatter(
        "%(asctime)s - %(levelname)s - %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
    )
    for handler in handlers:
        handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(level)
    for handler in handlers:
        root.addHandler(handler)


JWT_SECRET = _env("JWT_SECRET", "")
JWT_ALGORITHM = str(AUTH_CONFIG.get("algorithm", "HS256"))
ACCESS_TOKEN_MINUTES = int(AUTH_CONFIG.get("access_token_minutes", 30))
REFRESH_TOKEN_DAYS = int(AUTH_CONFIG.get("refresh_token_days", 30))
REFRESH_COOKIE_NAME = str(AUTH_CONFIG.get("refresh_cookie_name", "quire_refresh"))
REFRESH_COOKIE_SECURE = _flag(
    "REFRESH_COOKIE_SECURE", bool(AUTH_CONFIG.get("refresh_cookie_secure", False))
)
MIN_PASSWORD_LENGTH = int(AUTH_CONFIG.get("min_password_length", 8))
MAX_PASSWORD_BYTES = int(AUTH_CONFIG.get("max_password_bytes", 72))
MIN_USERNAME_LENGTH = int(AUTH_CONFIG.get("min_username_length", 3))
MAX_USERNAME_LENGTH = int(AUTH_CONFIG.get("max_username_length", 32))
MAX_NAME_LENGTH = int(AUTH_CONFIG.get("max_name_length", 100))

HEALTH_TIMEOUT = float(HEALTH_CONFIG.get("timeout_seconds", 2))
HEALTH_REQUIRED = frozenset(HEALTH_CONFIG.get("required") or ("postgres",))

LIMITS_ENABLED = _flag("LIMITS_ENABLED", bool(LIMITS_CONFIG.get("enabled", True)))
TRUSTED_PROXY = _flag("TRUSTED_PROXY", bool(LIMITS_CONFIG.get("trusted_proxy", False)))
LIMIT_RULES = {
    str(name): (int(rule["allow"]), int(rule["per_seconds"]))
    for name, rule in (LIMITS_CONFIG.get("rules") or {}).items()
}

API_TITLE = str(API_CONFIG.get("title", "Quire"))
API_VERSION = str(API_CONFIG.get("version", "0.1.0"))
API_CORS_ORIGINS = list(API_CONFIG.get("cors_origins") or [])
API_PAGE_SIZE = int(API_CONFIG.get("page_size", 20))
API_MAX_PAGE_SIZE = int(API_CONFIG.get("max_page_size", 100))
CHAT_TITLE_CHARS = int(API_CONFIG.get("chat_title_chars", 60))
CHAT_MEMORY_MESSAGES = int(API_CONFIG.get("chat_memory_messages", 8))
EVENTS_POLL_SECONDS = float(API_CONFIG.get("events_poll_seconds", 2.0))
EVENTS_HEARTBEAT_SECONDS = float(API_CONFIG.get("events_heartbeat_seconds", 15.0))


LLM_MODEL = _env("LLM_MODEL", LLM_CONFIG.get("model") or "chat")
LLM_TEMPERATURE = float(LLM_CONFIG.get("temperature", 0.2))
LLM_MAX_TOKENS = int(LLM_CONFIG.get("max_tokens", 1200))
LLM_TIMEOUT = float(LLM_CONFIG.get("timeout", 120))
LLM_MAX_RETRIES = int(LLM_CONFIG.get("max_retries", 3))

TOP_K = int(RETRIEVAL_CONFIG.get("top_k", 8))
MAX_TOP_K = int(RETRIEVAL_CONFIG.get("max_top_k", 50))
CONTEXT_TOKENS = int(RETRIEVAL_CONFIG.get("context_tokens", 6000))
MIN_SCORE = float(RETRIEVAL_CONFIG.get("min_score", 0.0))
MAX_QUESTION_CHARS = int(RETRIEVAL_CONFIG.get("max_question_chars", 2000))
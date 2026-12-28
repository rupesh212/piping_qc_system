import sys

from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_DEFAULT_KEY = "supersecretkey123changeme"


class Settings(BaseSettings):
    PROJECT_NAME: str = "Piping QA/QC System"
    DATABASE_URL: str = "postgresql://piping_user:piping_pass@db:5432/piping_qc"
    SECRET_KEY: str = _INSECURE_DEFAULT_KEY
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS: int = 10
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = 60
    LOG_LEVEL: str = "INFO"
    UPLOAD_DIR: str = "/app/uploads"
    MAX_UPLOAD_SIZE_MB: int = 50
    # Phase 4 OCR / Async worker settings
    OCR_PROVIDER: str = "tesseract"  # "tesseract" or "vision"
    OCR_QUEUE_MODE: str = "background"  # "background", "redis", or "sync"
    OCR_QUEUE_NAME: str = "piping_qc:ocr_jobs"
    OCR_MAX_RETRIES: int = 2
    VISION_OCR_API_KEY: str = ""
    VISION_OCR_BASE_URL: str = "https://api.openai.com/v1"
    VISION_OCR_MODEL: str = "gpt-4o-mini"
    VISION_OCR_TIMEOUT_SECONDS: int = 60
    REDIS_URL: str = ""
    # Observability & Storage (Batch B)
    METRICS_TOKEN: str = ""
    SENTRY_DSN: str = ""
    STORAGE_BACKEND: str = "local"  # "local" or "s3"
    S3_BUCKET: str = ""
    S3_REGION: str = "us-east-1"
    # Set ENVIRONMENT=production to enforce stricter security checks at startup.
    ENVIRONMENT: str = "development"

    model_config = SettingsConfigDict(env_file=".env")


settings = Settings()

if settings.SECRET_KEY == _INSECURE_DEFAULT_KEY:
    msg = (
        "CRITICAL: SECRET_KEY is set to the insecure default value. "
        "Set the SECRET_KEY environment variable to a strong, random secret."
    )
    if settings.ENVIRONMENT.lower() == "production":
        raise RuntimeError(msg)
    print(msg, file=sys.stderr)

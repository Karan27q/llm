import os
from dotenv import load_dotenv

load_dotenv()

_INSECURE_SECRET_PLACEHOLDERS = {
    "",
    "dev-key-change-in-production",
    "your-secret-key-change-this",
    "your_secret_key_here",
}


class Config:
    APP_ENV = os.getenv("APP_ENV", os.getenv("FLASK_ENV", "development")).lower()
    IS_PRODUCTION = APP_ENV == "production"

    SECRET_KEY = os.getenv("SECRET_KEY", "dev-key-change-in-production")
    DATABASE_URL = os.getenv("DATABASE_URL")
    GOOGLE_GEMINI_API_KEY = os.getenv("GOOGLE_GEMINI_API_KEY")

    _cookie_secure_env = os.getenv("SESSION_COOKIE_SECURE")
    SESSION_COOKIE_SECURE = (
        _cookie_secure_env.lower() == "true"
        if _cookie_secure_env is not None
        else IS_PRODUCTION
    )

    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URL", "memory://")
    TRUSTED_PROXY_COUNT = int(os.getenv("TRUSTED_PROXY_COUNT", "1" if IS_PRODUCTION else "0"))
    EMAIL_VERIFICATION_REQUIRED = os.getenv("EMAIL_VERIFICATION_REQUIRED", "false").lower() == "true"
    AUTO_RUN_MIGRATIONS = os.getenv(
        "AUTO_RUN_MIGRATIONS",
        "false" if IS_PRODUCTION else "true",
    ).lower() == "true"

    @classmethod
    def validate_runtime_config(cls) -> None:
        if cls.IS_PRODUCTION and cls.SECRET_KEY in _INSECURE_SECRET_PLACEHOLDERS:
            raise RuntimeError(
                "SECRET_KEY must be set to a strong random value in production."
            )

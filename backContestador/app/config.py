import os


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "change-me")
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://voice_user:voice_password@db:5432/voice_orders",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # One gevent worker serves every call; bound the pool and kill runaway queries.
    SQLALCHEMY_ENGINE_OPTIONS = (
        {
            "pool_size": int(os.getenv("DB_POOL_SIZE", "10")),
            "max_overflow": int(os.getenv("DB_MAX_OVERFLOW", "10")),
            "pool_timeout": 10,
            "pool_recycle": 1800,
            "pool_pre_ping": True,
            "connect_args": {
                "connect_timeout": 5,
                "options": f"-c statement_timeout={int(os.getenv('DB_STATEMENT_TIMEOUT_MS', '30000'))}",
            },
        }
        if SQLALCHEMY_DATABASE_URI.startswith("postgresql")
        else {}
    )
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # menú: hasta 8 fotos/PDF en una sola subida
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "change-me-jwt")
    JWT_ACCESS_TOKEN_EXPIRES = 60 * 60 * 12
    CORS_ORIGINS = [origin.strip() for origin in os.getenv("CORS_ORIGINS", "*").split(",") if origin.strip()]
    REGISTER_OPEN = os.getenv("REGISTER_OPEN", "false").lower() == "true"
    PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://localhost:18763").rstrip("/")
    # Where the web app lives (set-password links). Falls back to PUBLIC_BASE_URL.
    FRONTEND_BASE_URL = os.getenv("FRONTEND_BASE_URL", "").rstrip("/")
    TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
    TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
    TWILIO_VALIDATE_SIGNATURE = os.getenv("TWILIO_VALIDATE_SIGNATURE", "false").lower() == "true"
    TWILIO_STATUS_CALLBACK_URL = os.getenv("TWILIO_STATUS_CALLBACK_URL", "")
    TWILIO_HTTP_TIMEOUT_SECONDS = float(os.getenv("TWILIO_HTTP_TIMEOUT_SECONDS", "10"))
    # A business blocked for payment still gets its calls: they go to its human number instead of the bot.
    BLOCKED_BUSINESS_TRANSFER = os.getenv("BLOCKED_BUSINESS_TRANSFER", "true").lower() == "true"
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", os.getenv("VOICE_LIVE_MODEL", "gemini-3.8-live"))
    VOICE_LIVE_MODEL = os.getenv("VOICE_LIVE_MODEL", GEMINI_MODEL)
    GEMINI_HTTP_API_VERSION = os.getenv("GEMINI_HTTP_API_VERSION", "v1beta")
    GEMINI_VOICE_NAME = os.getenv("GEMINI_VOICE_NAME", "Aoede")
    GEMINI_LANGUAGE_CODE = os.getenv("GEMINI_LANGUAGE_CODE", "es-MX")
    # USD per 1M tokens, Gemini Live paid tier list price.
    GEMINI_PRICE_AUDIO_IN = float(os.getenv("GEMINI_PRICE_AUDIO_IN", "3.00"))
    GEMINI_PRICE_TEXT_IN = float(os.getenv("GEMINI_PRICE_TEXT_IN", "0.75"))
    GEMINI_PRICE_AUDIO_OUT = float(os.getenv("GEMINI_PRICE_AUDIO_OUT", "12.00"))
    GEMINI_PRICE_TEXT_OUT = float(os.getenv("GEMINI_PRICE_TEXT_OUT", "4.50"))
    BILLING_BASE_MXN = float(os.getenv("BILLING_BASE_MXN", "500"))
    BILLING_MARKUP = float(os.getenv("BILLING_MARKUP", "1.5"))
    BILLING_USD_MXN = float(os.getenv("BILLING_USD_MXN", "18.5"))
    # Platform billing and operations (admin front).
    TWILIO_NUMBER_MONTHLY_USD = float(os.getenv("TWILIO_NUMBER_MONTHLY_USD", "1.15"))
    BANXICO_TOKEN = os.getenv("BANXICO_TOKEN", "")
    BILLING_DUNNING_DAYS = int(os.getenv("BILLING_DUNNING_DAYS", "10"))
    DEMO_TWILIO_NUMBER = os.getenv("DEMO_TWILIO_NUMBER", "")
    GEMINI_TEXT_MODEL = os.getenv("GEMINI_TEXT_MODEL", "gemini-flash-latest")
    APP_COMMISSION_PCT = float(os.getenv("APP_COMMISSION_PCT", "30"))
    ALERT_SAME_NUMBER_PER_DAY = int(os.getenv("ALERT_SAME_NUMBER_PER_DAY", "8"))
    # Twilio inbound + Media Streams + Gemini Live audio, rough USD per call minute for projections.
    VOICE_EST_COST_PER_MIN_USD = float(os.getenv("VOICE_EST_COST_PER_MIN_USD", "0.035"))
    PLATFORM_ADMIN_EMAILS = [item.strip().lower() for item in os.getenv("PLATFORM_ADMIN_EMAILS", "").split(",") if item.strip()]
    PLATFORM_CONTACT_NAME = os.getenv("PLATFORM_CONTACT_NAME", "Bryan")
    PLATFORM_CONTACT_PHONE = os.getenv("PLATFORM_CONTACT_PHONE", "+52 686 156 0222")
    VOICE_WEBHOOK_PATH = os.getenv("VOICE_WEBHOOK_PATH", "/voice/incoming")
    VOICE_STREAM_PATH = os.getenv("VOICE_STREAM_PATH", "/api/v1/voice/twilio/media-stream")
    VOICE_STATUS_PATH = os.getenv("VOICE_STATUS_PATH", "/api/v1/voice/twilio/status")
    VOICE_STREAM_TOKEN_TTL_SECONDS = int(os.getenv("VOICE_STREAM_TOKEN_TTL_SECONDS", "300"))
    VOICE_START_OF_SPEECH_SENSITIVITY = os.getenv("VOICE_START_OF_SPEECH_SENSITIVITY", "START_SENSITIVITY_LOW")
    VOICE_ACTIVITY_HANDLING = os.getenv("VOICE_ACTIVITY_HANDLING", "NO_INTERRUPTION")
    VOICE_SILENCE_HANGUP_SECONDS = float(os.getenv("VOICE_SILENCE_HANGUP_SECONDS", "30"))
    VOICE_MAX_CALL_SECONDS = float(os.getenv("VOICE_MAX_CALL_SECONDS", "480"))
    VOICE_END_OF_SPEECH_SENSITIVITY = os.getenv("VOICE_END_OF_SPEECH_SENSITIVITY", "END_SENSITIVITY_HIGH")
    VOICE_PREFIX_PADDING_MS = int(os.getenv("VOICE_PREFIX_PADDING_MS", "200"))
    VOICE_SILENCE_DURATION_MS = int(os.getenv("VOICE_SILENCE_DURATION_MS", "700"))
    VOICE_TRANSCRIPT_EVENTS_V2 = os.getenv("VOICE_TRANSCRIPT_EVENTS_V2", "false").lower() == "true"
    VOICE_AUDIO_DIAGNOSTICS = os.getenv("VOICE_AUDIO_DIAGNOSTICS", "true").lower() == "true"
    VOICE_CONTEXT_TRIGGER_TOKENS = int(os.getenv("VOICE_CONTEXT_TRIGGER_TOKENS", "10000"))
    VOICE_CONTEXT_TARGET_TOKENS = int(os.getenv("VOICE_CONTEXT_TARGET_TOKENS", "6000"))
    GEMINI_CONNECT_RETRIES = int(os.getenv("GEMINI_CONNECT_RETRIES", "2"))
    # Calls still "connecting"/"active" after this long lost their bridge (deploy, crash).
    VOICE_STALE_CALL_MINUTES = int(os.getenv("VOICE_STALE_CALL_MINUTES", "15"))
    UPLOAD_FOLDER = os.getenv(
        "UPLOAD_FOLDER",
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "uploads"),
    )


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False


class TestingConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    JWT_SECRET_KEY = "testing-jwt-key-with-at-least-32-bytes"
    TWILIO_VALIDATE_SIGNATURE = False
    PUBLIC_BASE_URL = "https://voice.example.test"
    TWILIO_ACCOUNT_SID = "AC00000000000000000000000000000000"
    TWILIO_AUTH_TOKEN = "testing-twilio-token"
    GEMINI_API_KEY = "test-key"


config_by_name = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
    "default": DevelopmentConfig,
}

"""Central app configuration loaded from environment variables."""
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


class Config:
    APP_SECRET_KEY = os.getenv("APP_SECRET_KEY", "dev-insecure-change-me")
    ENABLE_EVAL_HOOKS = os.getenv("ENABLE_EVAL_HOOKS", "false").lower() in ("1", "true", "yes")
    DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{ROOT_DIR / 'ndr_rescue.db'}")
    # Render/Heroku sometimes emit postgres:// which SQLAlchemy 2.x rejects
    if DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
    elif DATABASE_URL.startswith("postgresql+psycopg://"):
        DATABASE_URL = DATABASE_URL.replace("postgresql+psycopg://", "postgresql://", 1)

    CORS_ORIGINS = [
        o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()
    ]

    TMS_BASE_URL = os.getenv("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net").rstrip("/")
    TMS_API_KEY = os.getenv("TMS_API_KEY", "")
    TMS_WEBHOOK_SECRET = os.getenv("TMS_WEBHOOK_SECRET", "")

    GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    GROQ_INPUT_COST_INR_PER_1M = float(os.getenv("GROQ_INPUT_COST_INR_PER_1M", "4.2"))
    GROQ_OUTPUT_COST_INR_PER_1M = float(os.getenv("GROQ_OUTPUT_COST_INR_PER_1M", "6.7"))
    CHAT_COST_INR_PER_CONVERSATION = float(os.getenv("CHAT_COST_INR_PER_CONVERSATION", "0.35"))

    OPS_ADMIN_EMAIL = os.getenv("OPS_ADMIN_EMAIL", "ops@dellivery.local")
    OPS_ADMIN_PASSWORD = os.getenv("OPS_ADMIN_PASSWORD", "OpsDemo@2026")
    OPS_ADMIN_NAME = os.getenv("OPS_ADMIN_NAME", "Fatima (NDR Desk)")

    BRANDS_CONFIG_PATH = ROOT_DIR / "config" / "brands.json"

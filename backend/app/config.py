import os
import json
from dotenv import load_dotenv

load_dotenv()

APP_ENV = os.getenv("APP_ENV", "development").lower()
ALLOW_ANONYMOUS_READS = os.getenv(
    "ALLOW_ANONYMOUS_READS", "1" if APP_ENV == "development" else "0"
).strip().lower() in {"1", "true", "yes", "on"}

SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me-please-use-32-bytes")
DEVICE_API_KEY = os.getenv("DEVICE_API_KEY", "dev-device-key")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./cwprs.db")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "720"))
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
ADMIN_EMAILS = {
    email.strip().lower()
    for email in os.getenv("ADMIN_EMAILS", "").split(",")
    if email.strip()
}
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if o.strip()
]
MEDIA_DIR = os.getenv("MEDIA_DIR", "media")
try:
    DEVICE_API_KEYS = json.loads(os.getenv("DEVICE_API_KEYS_JSON", "{}"))
except ValueError as exc:
    raise RuntimeError("DEVICE_API_KEYS_JSON must contain valid JSON") from exc
if not isinstance(DEVICE_API_KEYS, dict) or any(not isinstance(key, str) or not isinstance(value, str) for key, value in DEVICE_API_KEYS.items()):
    raise RuntimeError("DEVICE_API_KEYS_JSON must be an object of device IDs and string keys")

if APP_ENV == "production":
    placeholders = {
        "dev-secret-change-me",
        "dev-secret-change-me-please-use-32-bytes",
        "change-this-to-a-long-random-string",
    }
    device_keys_valid = all(isinstance(key, str) and len(key) >= 24 for key in DEVICE_API_KEYS.values())
    if SECRET_KEY in placeholders or len(SECRET_KEY) < 32 or len(DEVICE_API_KEY) < 24 or not device_keys_valid:
        raise RuntimeError("Production SECRET_KEY must be at least 32 characters and DEVICE_API_KEY at least 24 characters")
    if ALLOW_ANONYMOUS_READS:
        raise RuntimeError("ALLOW_ANONYMOUS_READS must be disabled in production")

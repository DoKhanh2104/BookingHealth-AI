from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache
from typing import List


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # ── MySQL ──────────────────────────────────────────────────────────
    MYSQL_HOST: str = "localhost"
    MYSQL_PORT: int = 3307
    MYSQL_DB: str = "bookinghealth"
    MYSQL_USER: str = "root"
    MYSQL_PASSWORD: str = "root"

    @property
    def mysql_url(self) -> str:
        return (
            f"mysql+pymysql://{self.MYSQL_USER}:{self.MYSQL_PASSWORD}"
            f"@{self.MYSQL_HOST}:{self.MYSQL_PORT}/{self.MYSQL_DB}"
            "?charset=utf8mb4"
        )

    # ── Google Gemini ──────────────────────────────────────────────────
    GOOGLE_API_KEY: str = ""
    # Model chính — nếu hết quota sẽ tự động thử các model trong FALLBACK_MODELS
    GEMINI_MODEL: str = "gemini-2.5-flash-lite"
    # Danh sách model dự phòng, cách nhau bằng dấu phẩy (theo thứ tự ưu tiên)
    # Để trống = chỉ dùng GEMINI_MODEL
    GEMINI_FALLBACK_MODELS: str = "gemini-2.0-flash,gemini-1.5-flash,gemini-2.0-flash-lite"
    EMBEDDING_MODEL: str = "models/text-embedding-004"

    @property
    def model_priority_list(self) -> List[str]:
        """Trả về danh sách model theo thứ tự ưu tiên (model chính đứng đầu)."""
        models = [self.GEMINI_MODEL]
        if self.GEMINI_FALLBACK_MODELS:
            for m in self.GEMINI_FALLBACK_MODELS.split(","):
                m = m.strip()
                if m and m not in models:
                    models.append(m)
        return models

    # ── ChromaDB ───────────────────────────────────────────────────────
    CHROMA_PERSIST_DIR: str = "./chroma_db"
    CHROMA_COLLECTION: str = "bookinghealth_docs"

    # ── Server ─────────────────────────────────────────────────────────
    HOST: str = "0.0.0.0"
    PORT: int = 8084
    ALLOWED_ORIGINS: str = "http://localhost:5173,http://localhost:5174"

    @property
    def origins_list(self) -> list:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",")]

    # ── Java BE (optional, for future proxy) ──────────────────────────
    JAVA_API_URL: str = "http://localhost:8083/api"


@lru_cache
def get_settings() -> Settings:
    return Settings()

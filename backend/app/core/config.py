import os
from pathlib import Path

from pydantic import BaseModel, field_validator


class Settings(BaseModel):
    service_name: str = "button-studio-api"
    version: str = "0.1.0"
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    storage_dir: Path = Path(__file__).resolve().parents[2] / "storage"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


settings = Settings(
    cors_origins=os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"),
    storage_dir=Path(os.getenv("STORAGE_DIR", str(Path(__file__).resolve().parents[2] / "storage"))),
)

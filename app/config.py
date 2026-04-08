"""Application settings loaded from .env."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
_env_path = BASE_DIR / ".env"
load_dotenv(_env_path)


class Settings:
    DASH_USER: str = os.getenv("DASH_USER", "admin")
    DASH_PASSWORD: str = os.getenv("DASH_PASSWORD", "change-me")
    DB_PATH: str = os.getenv("DB_PATH", str(BASE_DIR / "leituras.db"))
    SERIAL_BAUD: int = int(os.getenv("SERIAL_BAUD", "115200"))
    SERIAL_PORT: str = os.getenv("SERIAL_PORT", "COM4")
    SERIAL_SCAN_INTERVAL: float = float(os.getenv("SERIAL_SCAN_INTERVAL", "3"))
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))
    OPEN_BROWSER: bool = os.getenv("OPEN_BROWSER", "0").lower() in {"1", "true", "yes"}

    @property
    def local_url(self) -> str:
        host = "127.0.0.1" if self.HOST in {"0.0.0.0", "::"} else self.HOST
        return f"http://{host}:{self.PORT}"


settings = Settings()

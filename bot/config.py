from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
import os

PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    openai_api_key: str
    google_sheet_id: str
    gcp_credentials_path: Path
    whitelist_user_ids: frozenset[int]
    img_dir: Path
    db_path: Path
    log_path: Path
    datetime_format: str


def _required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Environment variable {name} is missing or empty. Check your .env file.")
    return value


def _parse_whitelist(raw: str) -> frozenset[int]:
    ids: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            ids.add(int(part))
        except ValueError as exc:
            raise RuntimeError(f"WHITELIST_USER_IDS contains a non-integer value: {part!r}") from exc
    if not ids:
        raise RuntimeError("WHITELIST_USER_IDS is empty. Add at least one Telegram user_id.")
    return frozenset(ids)


def _build_settings() -> Settings:
    gcp_path = PROJECT_ROOT / _required("GCP_CREDENTIALS_PATH")
    if not gcp_path.is_file():
        raise RuntimeError(f"GCP credentials file not found at {gcp_path}")

    img_dir = PROJECT_ROOT / "img"
    img_dir.mkdir(exist_ok=True)

    return Settings(
        telegram_bot_token=_required("TELEGRAM_BOT_TOKEN"),
        openai_api_key=_required("OPENAI_API_KEY"),
        google_sheet_id=_required("GOOGLE_SHEET_ID"),
        gcp_credentials_path=gcp_path,
        whitelist_user_ids=_parse_whitelist(_required("WHITELIST_USER_IDS")),
        img_dir=img_dir,
        db_path=PROJECT_ROOT / "bot.db",
        log_path=PROJECT_ROOT / "bot.log",
        datetime_format="%H:%M %d.%m.%Y",
    )


settings = _build_settings()

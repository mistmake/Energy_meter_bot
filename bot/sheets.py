import gspread
from google.oauth2.service_account import Credentials
from gspread import Worksheet

from bot.config import settings
from bot.db import SpotsSummary

_SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

_worksheet: Worksheet | None = None


def _get_worksheet() -> Worksheet:
    global _worksheet
    if _worksheet is None:
        creds = Credentials.from_service_account_file(
            str(settings.gcp_credentials_path), scopes=_SCOPES
        )
        client = gspread.authorize(creds)
        _worksheet = client.open_by_key(settings.google_sheet_id).sheet1
    return _worksheet


def get_sheet_url() -> str:
    return f"https://docs.google.com/spreadsheets/d/{settings.google_sheet_id}/"


def _cell(value: float | None) -> float | str:
    return "" if value is None else value


def full_sync(summary: SpotsSummary) -> None:
    ws = _get_worksheet()
    header = ["Счётчик", "Предыдущее", "Последнее", "Разница"]
    rows = [header]
    for s in summary.spots:
        rows.append([s.name, _cell(s.prev_value), _cell(s.curr_value), _cell(s.diff)])
    ws.clear()
    ws.update(range_name="A1", values=rows, value_input_option="USER_ENTERED")

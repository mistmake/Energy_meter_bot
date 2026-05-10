from datetime import datetime

import gspread
from google.oauth2.service_account import Credentials
from gspread import Worksheet

from bot.config import settings
from bot.db import Record

_SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

_HEADER = ["Дата", "Счётчик", "Значение", "Пользователь"]

_worksheet: Worksheet | None = None


def _get_worksheet() -> Worksheet:
    global _worksheet
    if _worksheet is None:
        creds = Credentials.from_service_account_file(
            str(settings.gcp_credentials_path), scopes=_SCOPES
        )
        client = gspread.authorize(creds)
        _worksheet = client.open_by_key(settings.google_sheet_id).sheet1
        _ensure_header(_worksheet)
    return _worksheet


def _ensure_header(ws: Worksheet) -> None:
    first_row = ws.row_values(1)
    if first_row != _HEADER:
        ws.update(range_name="A1", values=[_HEADER])


def get_sheet_url() -> str:
    return f"https://docs.google.com/spreadsheets/d/{settings.google_sheet_id}/"


def _format_row(date: datetime, spot_name: str, value: float, username: str | None) -> list:
    return [date.strftime(settings.datetime_format), spot_name, value, username or ""]


def append_row(date: datetime, spot_name: str, value: float, username: str | None) -> None:
    ws = _get_worksheet()
    ws.append_row(_format_row(date, spot_name, value, username), value_input_option="USER_ENTERED")


def full_sync(records: list[Record]) -> None:
    ws = _get_worksheet()
    rows = [_HEADER] + [_format_row(r.date, r.spot_name, r.value, r.username) for r in records]
    ws.update(range_name="A1", values=rows, value_input_option="USER_ENTERED")

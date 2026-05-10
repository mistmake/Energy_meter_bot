import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Iterator

from bot.config import settings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS USERS (
    id       INTEGER PRIMARY KEY,
    username TEXT
);

CREATE TABLE IF NOT EXISTS SPOTS (
    number INTEGER PRIMARY KEY,
    name   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS RECORDS (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    spot_num INTEGER NOT NULL REFERENCES SPOTS(number),
    value    REAL    NOT NULL,
    date     TEXT    NOT NULL,
    user_id  INTEGER NOT NULL REFERENCES USERS(id),
    photo    TEXT
);

CREATE INDEX IF NOT EXISTS idx_records_date ON RECORDS(date DESC);
"""


@dataclass(frozen=True)
class Spot:
    number: int
    name: str


@dataclass(frozen=True)
class Record:
    id: int
    spot_num: int
    spot_name: str
    value: float
    date: datetime
    user_id: int
    username: str | None
    photo: str | None


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(settings.db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with _connect() as conn:
        conn.executescript(_SCHEMA)


def add_user(user_id: int, username: str | None) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO USERS (id, username) VALUES (?, ?) "
            "ON CONFLICT(id) DO UPDATE SET username = excluded.username",
            (user_id, username),
        )


def add_spot(name: str, number: int) -> None:
    with _connect() as conn:
        conn.execute("INSERT INTO SPOTS (number, name) VALUES (?, ?)", (number, name))


def get_spots() -> list[Spot]:
    with _connect() as conn:
        rows = conn.execute("SELECT number, name FROM SPOTS ORDER BY number").fetchall()
    return [Spot(number=r["number"], name=r["name"]) for r in rows]


def add_record(spot_num: int, value: float, user_id: int, photo_path: str | None) -> tuple[int, datetime]:
    date = datetime.now().replace(microsecond=0)
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO RECORDS (spot_num, value, date, user_id, photo) VALUES (?, ?, ?, ?, ?)",
            (spot_num, value, date.isoformat(timespec="seconds"), user_id, photo_path),
        )
        return cur.lastrowid, date


def _row_to_record(row: sqlite3.Row) -> Record:
    return Record(
        id=row["id"],
        spot_num=row["spot_num"],
        spot_name=row["spot_name"],
        value=row["value"],
        date=datetime.fromisoformat(row["date"]),
        user_id=row["user_id"],
        username=row["username"],
        photo=row["photo"],
    )


_SELECT_RECORDS_JOINED = """
SELECT
    r.id        AS id,
    r.spot_num  AS spot_num,
    s.name      AS spot_name,
    r.value     AS value,
    r.date      AS date,
    r.user_id   AS user_id,
    u.username  AS username,
    r.photo     AS photo
FROM RECORDS r
JOIN SPOTS s ON s.number = r.spot_num
JOIN USERS u ON u.id     = r.user_id
"""


def get_last_records(n: int = 10) -> list[Record]:
    with _connect() as conn:
        rows = conn.execute(
            _SELECT_RECORDS_JOINED + " ORDER BY r.date DESC, r.id DESC LIMIT ?",
            (n,),
        ).fetchall()
    return [_row_to_record(r) for r in rows]


def get_all_records_full() -> list[Record]:
    with _connect() as conn:
        rows = conn.execute(_SELECT_RECORDS_JOINED + " ORDER BY r.date ASC, r.id ASC").fetchall()
    return [_row_to_record(r) for r in rows]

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
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS RECORDS (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    spot_id  INTEGER NOT NULL REFERENCES SPOTS(id),
    value    REAL    NOT NULL,
    date     TEXT    NOT NULL,
    user_id  INTEGER NOT NULL REFERENCES USERS(id),
    photo    TEXT
);

CREATE INDEX IF NOT EXISTS idx_records_date ON RECORDS(date DESC);
"""


@dataclass(frozen=True)
class Spot:
    id: int
    name: str


@dataclass(frozen=True)
class Record:
    id: int
    spot_name: str
    value: float
    date: str
    photo: str | None


@dataclass(frozen=True)
class SpotSummary:
    name: str
    prev_value: float | None
    curr_value: float | None
    curr_date: str | None

    @property
    def diff(self) -> float | None:
        if self.prev_value is None or self.curr_value is None:
            return None
        return self.curr_value - self.prev_value


@dataclass(frozen=True)
class SpotsSummary:
    spots: list[SpotSummary]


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


def add_spot(name: str) -> int:
    with _connect() as conn:
        cur = conn.execute("INSERT INTO SPOTS (name) VALUES (?)", (name,))
        return cur.lastrowid


def get_spots() -> list[Spot]:
    with _connect() as conn:
        rows = conn.execute("SELECT id, name FROM SPOTS ORDER BY id").fetchall()
    return [Spot(id=r["id"], name=r["name"]) for r in rows]


def add_record(
    spot_id: int,
    value: float,
    user_id: int,
    photo_path: str | None,
    date: datetime | None = None,
) -> tuple[int, datetime]:
    if date is None:
        date = datetime.now().replace(microsecond=0)
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO RECORDS (spot_id, value, date, user_id, photo) VALUES (?, ?, ?, ?, ?)",
            (spot_id, value, date.isoformat(timespec="seconds"), user_id, photo_path),
        )
        return cur.lastrowid, date


def _record_from_row(row: sqlite3.Row) -> Record:
    return Record(
        id=row["id"],
        spot_name=row["spot_name"],
        value=row["value"],
        date=row["date"],
        photo=row["photo"],
    )


def get_records_for_spot(spot_id: int) -> list[Record]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT r.id, s.name AS spot_name, r.value, r.date, r.photo "
            "FROM RECORDS r JOIN SPOTS s ON s.id = r.spot_id "
            "WHERE r.spot_id = ? "
            "ORDER BY r.date DESC, r.id DESC",
            (spot_id,),
        ).fetchall()
    return [_record_from_row(r) for r in rows]


def get_record_by_id(record_id: int) -> Record | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT r.id, s.name AS spot_name, r.value, r.date, r.photo "
            "FROM RECORDS r JOIN SPOTS s ON s.id = r.spot_id "
            "WHERE r.id = ?",
            (record_id,),
        ).fetchone()
    return _record_from_row(row) if row else None


def get_last_record_for_spot(spot_id: int) -> Record | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT r.id, s.name AS spot_name, r.value, r.date, r.photo "
            "FROM RECORDS r JOIN SPOTS s ON s.id = r.spot_id "
            "WHERE r.spot_id = ? "
            "ORDER BY r.date DESC, r.id DESC LIMIT 1",
            (spot_id,),
        ).fetchone()
    return _record_from_row(row) if row else None


def get_last_record_by_user(user_id: int) -> Record | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT r.id, s.name AS spot_name, r.value, r.date, r.photo "
            "FROM RECORDS r JOIN SPOTS s ON s.id = r.spot_id "
            "WHERE r.user_id = ? "
            "ORDER BY r.date DESC, r.id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
    return _record_from_row(row) if row else None


def rename_spot(spot_id: int, new_name: str) -> None:
    with _connect() as conn:
        conn.execute("UPDATE SPOTS SET name = ? WHERE id = ?", (new_name, spot_id))


def delete_spot(spot_id: int) -> list[str]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT photo FROM RECORDS WHERE spot_id = ? AND photo IS NOT NULL",
            (spot_id,),
        ).fetchall()
        photos = [r["photo"] for r in rows]
        conn.execute("DELETE FROM RECORDS WHERE spot_id = ?", (spot_id,))
        conn.execute("DELETE FROM SPOTS WHERE id = ?", (spot_id,))
    return photos


def count_records_for_spot(spot_id: int) -> tuple[int, int]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS total, "
            "COUNT(CASE WHEN photo IS NOT NULL THEN 1 END) AS with_photo "
            "FROM RECORDS WHERE spot_id = ?",
            (spot_id,),
        ).fetchone()
    return row["total"], row["with_photo"]


def delete_record(record_id: int) -> str | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT photo FROM RECORDS WHERE id = ?", (record_id,)
        ).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM RECORDS WHERE id = ?", (record_id,))
        return row["photo"]


_SUMMARY_SQL = """
WITH ranked AS (
    SELECT spot_id, value, date,
           ROW_NUMBER() OVER (PARTITION BY spot_id ORDER BY date DESC, id DESC) AS rn
      FROM RECORDS
)
SELECT s.id   AS spot_id,
       s.name AS name,
       MAX(CASE WHEN r.rn = 1 THEN r.value END) AS curr_value,
       MAX(CASE WHEN r.rn = 1 THEN r.date  END) AS curr_date,
       MAX(CASE WHEN r.rn = 2 THEN r.value END) AS prev_value
  FROM SPOTS s
  LEFT JOIN ranked r ON r.spot_id = s.id AND r.rn <= 2
 GROUP BY s.id, s.name
 ORDER BY s.id
"""


def get_spots_summary() -> SpotsSummary:
    with _connect() as conn:
        rows = conn.execute(_SUMMARY_SQL).fetchall()
    return SpotsSummary(spots=[
        SpotSummary(
            name=row["name"],
            prev_value=row["prev_value"],
            curr_value=row["curr_value"],
            curr_date=row["curr_date"],
        )
        for row in rows
    ])

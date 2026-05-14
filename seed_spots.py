"""
Перезаписывает список счётчиков в bot.db.
ВНИМАНИЕ: удаляет все существующие записи (RECORDS) и счётчики (SPOTS).
Запуск: .venv/bin/python seed_spots.py
"""

from bot import db

SPOT_NAMES = [
    "Дробилка",
    "2ой подстанции",
    "Главный подстанции",
    "Синий вагон дроб.",
    "Электрокар",
    "Бокс две ямы",
    "Автомастерская",
    "Наша терр",
    "Главный верх площ",
    "Битум у нас",
    "Металлисты",
    "Орис Пром",
    "Ангар, Чан",
    "Билайн",
    "Теле2 наш",
    "Теле2 их",
    "Битум у них",
    "От НИВЫ",
    "Скл 5 речка",
    "Скл 5 дорога",
    "Скл 4",
    "Скл 3 дорога",
    "Скл 3 речка",
    "Скл 2 речка",
    "Скл 2 дорога",
    "Скл 1 речка",
    "Скл 1 дорога",
    "Охрана",
    "Столб охрана",
    "Миша",
    "Костя",
    "Столб Касыма",
    "Касым",
    "Казахи",
    "Ангар упал",
    "Ворота 4",
    "Артем 1",
    "Артем 2",
    "Абдуали",
    "Игорь",
    "Чан",
]


def main() -> None:
    db.init_db()
    with db._connect() as conn:
        records_count = conn.execute("SELECT COUNT(*) FROM RECORDS").fetchone()[0]
        spots_count = conn.execute("SELECT COUNT(*) FROM SPOTS").fetchone()[0]
        if records_count or spots_count:
            print(f"В базе сейчас: {spots_count} счётчиков, {records_count} записей.")
            answer = input("Всё это будет удалено. Продолжить? (y/N): ").strip().lower()
            if answer != "y":
                print("Отменено.")
                return
        conn.execute("DELETE FROM RECORDS")
        conn.execute("DELETE FROM SPOTS")
        conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('SPOTS', 'RECORDS')")
        for name in SPOT_NAMES:
            conn.execute("INSERT INTO SPOTS (name) VALUES (?)", (name,))
    print(f"Готово: добавлено {len(SPOT_NAMES)} счётчиков.")


if __name__ == "__main__":
    main()

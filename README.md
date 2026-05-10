# Energy Meter Bot

Telegram-бот для учёта показаний счётчиков. Пользователь присылает фото счётчика или число — бот распознаёт значение через GPT-4o Vision, спрашивает счётчик, сохраняет запись в SQLite и зеркалит в Google Sheets.

## Стек

- **aiogram 3** — фреймворк Telegram-бота
- **OpenAI GPT-4o Vision** — извлечение показаний с фото
- **gspread** — синхронизация с Google Sheets
- **SQLite** — основное хранилище

## Установка

### 1. Получить ключи

- **Telegram Bot Token** — у [@BotFather](https://t.me/BotFather)
- **OpenAI API Key** — на [platform.openai.com](https://platform.openai.com/api-keys)
- **Google Cloud Service Account JSON** + ID Google Sheet, расшаренной с email сервисного аккаунта (см. `notes/md-description.md`)
- **Свой Telegram user_id** — у [@userinfobot](https://t.me/userinfobot)

### 2. Настроить

```bash
cp .env.example .env
```

Заполнить `.env` своими значениями. Положить файл `gcp-credentials.json` в корень проекта.

### 3. Установить зависимости

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 4. Запустить

```bash
python -m bot.main
```

## Команды

| Команда | Действие |
|---|---|
| `/start` | Запуск бота, показ клавиатуры |
| `/data` | Последние 10 записей + ссылка на Google Sheet |
| `/add_spot` | Добавить новый счётчик (формат: `имя номер`) |
| `/sync` | Полная синхронизация БД → Google Sheets |
| `/cancel` | Отмена текущего действия |

## Архитектура

Event-driven бот с FSM (Finite State Machine) для многошаговых сценариев. SQLite — источник истины; Google Sheets — read-only зеркало, обновляемое после каждой записи. Полное описание — в `notes/md-description.md`.

## Файлы

```
bot/
  handlers/
    meter.py       # фото/текст → выбор счётчика → подтверждение
    commands.py    # /start, /data, /add_spot, /sync, /cancel
  states.py        # FSM-состояния
  db.py            # SQLite CRUD
  sheets.py        # Google Sheets sync
  photo.py         # GPT-4o Vision extraction
  middlewares.py   # whitelist
  config.py        # загрузка .env
  main.py          # entry point
notes/
  md-description.md  # детальное описание проекта
img/               # сохранённые фото счётчиков
bot.db             # SQLite база (создаётся при запуске)
bot.log            # логи (создаётся при запуске)
```

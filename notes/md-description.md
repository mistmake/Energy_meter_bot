# Process

## Stack

1. OpenAI API
2. TG API
3. Logger
4. Google Sheets
5. SQLite

---

## Database schema

### RECORDS (sorted by date)

- `id` — unique
- `spot_num`
- `value`
- `date`
- `user_id`
- `photo` / `path to photo`

### SPOTS

- `number` — unique
- `name`

### USERS

- `id`
- `username`

**Связи:**
- `RECORDS.spot_num` → `SPOTS.number` (FK)
- `RECORDS.user_id` → `USERS.id` (FK)

### ER-диаграмма

```mermaid
erDiagram
    RECORDS }o--|| SPOTS : "spot_num to number"
    RECORDS }o--|| USERS : "user_id to id"

    RECORDS {
        int id PK "unique"
        int spot_num FK
        float value
        date date
        int user_id FK
        string photo "path to photo"
    }

    SPOTS {
        int number PK "unique"
        string name
    }

    USERS {
        int id PK "Telegram user_id"
        string username
    }
```


---

## Architecture

The bot is **event-driven**: every incoming message triggers a handler, which runs and returns. There is no way to pause a function and wait for the next user message — each message is a separate event.

Multi-step flows (photo → spot choice → confirmation) are handled with **FSM (Finite State Machine)**. Each user has a current state stored in `FSMContext`. Handlers are registered for specific states and only fire when the user is in the matching state.

### States

```
IDLE (default, no active state)
  → photo or number received  → waiting_spot_choice   [saved: value, photo_path]
  → spot selected             → waiting_confirmation  [saved: + spot_num]
  → confirmed                 → IDLE                  [write to DB, clear state]
  → /cancel (any state)       → IDLE                  [clear state, no write]

  → /add_spot                 → waiting_spot_data
  → spot data received        → IDLE                  [write to SPOTS, clear state]
  → /cancel                   → IDLE                  [clear state]
```

Defined as:

```python
class MeterForm(StatesGroup):
    waiting_spot_choice  = State()
    waiting_confirmation = State()

class AddSpotForm(StatesGroup):
    waiting_spot_data = State()
```

### Storage

FSM state is backed by `MemoryStorage` (in-RAM). Data is lost on restart — acceptable for this bot: the user simply starts over, no DB data is lost.

### Project structure

```
bot/
  handlers/
    meter.py      # main flow handlers (photo → spot → confirm)
    commands.py   # /start, /data, /add_spot, /sync
  states.py       # MeterForm(StatesGroup)
  db.py           # write_to_db, get_records, ...
  sheets.py       # sync to Google Sheets
  photo.py        # extract_data_from_photo (GPT-4o Vision)
  main.py         # entry point, router registration
```

---

## Main flow (обработка ввода)

```mermaid
flowchart TD
    Start([Start])
    Receive[Receive input]
    HasPhoto{If there is a photo}
    OneLine{If there is only one \n line with integer }
    OtherInput{If any other input}

    ExtractFromPhoto[Extract from photo]
    ValidatePhoto{valid?}
    AskRetry1[Ask retry]

    ValidateValue["Validate value: return value greater than 0"]
    ValidateInt{valid?}
    AskRetry2[Ask retry]

    AskRetry3[Ask retry]

    SendMultiChoice["send multi-choice menu with names of spots"]
    WriteChoice["Write choice to s_num"]

    SendVerification[Send: verification message]
    VerifyChoice{correct?}
    AskRetry4[Ask retry]

    WriteDB["Write to DB:<br/>- Get data from FSM context<br/>- Get user_id from Telegram context<br/>- Set date = datetime.now()<br/>- Write all data to new entry"]
    SyncGS[Sync to Google Sheets: append row]
    SendSuccess[Send: Запись успешно сохранена]

    Start --> Receive
    Receive --> HasPhoto
    Receive --> OneLine
    Receive --> OtherInput

    HasPhoto --> ExtractFromPhoto
    ExtractFromPhoto --> ValidatePhoto
    ValidatePhoto -->|No| AskRetry1
    ValidatePhoto -->|Yes| SendMultiChoice

    OneLine --> ValidateValue
    ValidateValue --> ValidateInt
    ValidateInt -->|No| AskRetry2
    ValidateInt -->|Yes| SendMultiChoice

    OtherInput --> AskRetry3

    SendMultiChoice --> WriteChoice
    WriteChoice --> SendVerification
    SendVerification --> VerifyChoice
    VerifyChoice -->|if correct| WriteDB
    VerifyChoice -->|if incorrect| AskRetry4

    WriteDB --> SyncGS
    SyncGS --> SendSuccess
```

---

## Действия / процедуры

### Validate value

`return value > 0`

### Extract photo

- Receive photo, save to folder `/img`
- Write path to `<photo>`
- Extract data from photo
- If data is invalid → try extract one more
- If still invalid, return None

### Extract data from photo

**Input:** image file path
**Output:** `float` or `None`

- Encode image to base64
- Send to **GPT-4o Vision** with prompt:
  > «На фото счётчик. Извлеки показание — только число без единиц. Если не можешь определить — ответь null.»
- Parse response: strip whitespace, replace `,` → `.`, cast to `float`
- If parsing fails or response is `null` → retry once (second API call)
- If still invalid → return `None`

### Send multi-choice menu with names of spots

Сообщение:

> Выберите счетчик:
>
> [кнопки со счётчиками]

Write choice to `<s_num>`.

### Send: verification message

Сообщение:

> Проверьте ввод
>
> Счетчик: `<name>`, #`<spot>`
> Значение: `<value>` Кв.
> Дата: `<date>`
>
> [Корректно] [Некорректно]

### Ask retry

Сообщение:

> Значение не определено или не корректно.
> Попробуйте ввести значение еще раз одним из способов:
> 1. Фото счетчика
> 2. Значение счетчика.

### Write to DB

- Get data from FSM context: `value`, `photo_path`, `spot_num`
- Get `user_id` and `username` from Telegram message context
- Set `date = datetime.now()`
- Write all data to new entry in RECORDS

Лог: `Запись успешно сохранена`

### Sync to Google Sheets (append row)

**Trigger:** after successful `Write to DB`

- Append row to sheet: `[date, spot_name, value, username]`

### Sync DB to Sheets (full rewrite)

**Trigger:** `/sync` command

- Fetch all records from RECORDS joined with SPOTS and USERS
- Overwrite sheet row by row (do not clear first — avoids data loss if connection drops mid-write)
- Use `gspread` batch update

---

## Logging

Standard Python `logging` from stdlib. Configured once at entry point; each module uses `logger = logging.getLogger(__name__)`.

Output: console + `bot.log` file.

### Levels

| Level | When |
|---|---|
| `INFO` | Bot start, user commands, successful DB write |
| `WARNING` | Invalid input, GPT retry, user cancelled |
| `ERROR` | API failure (OpenAI / Telegram), DB write failure |
| `DEBUG` | Raw GPT responses, SQL queries (dev only) |

### Log points

```
INFO    /start from user_id=123 (username=foo)
INFO    Photo received, saved to /img/abc.jpg
WARNING GPT returned null, retry #1
ERROR   GPT returned null after retry, returning None
INFO    User selected spot_num=2
INFO    Record saved: spot=2, value=1234.5, date=2026-05-08, user=123
ERROR   DB write failed: <traceback>
```

### Do not log

- Base64 image data
- API tokens and keys

---

## Google Sheets

SQLite is the source of truth. Google Sheets is a read-only mirror — updated after every successful DB write.

Quick view inside the bot is handled by `/data` (last 10 records). Full history is available via the Sheets link returned by `/data`.

### Sync to Sheets

**Trigger:** after successful `Write to DB`

- Append a row to the sheet: `[date, spot_name, value, username]`
- Use `gspread` library

### Do not use Sheets as DB

No transactions, no FK, slow queries — SQLite is strictly better for storage.

---

## Команды бота

### `/start`

```mermaid
flowchart TD
    Cmd(["/start"])
    SendStart["Send: Пришлите фото счетчика в чат, чтобы создать новую запись"]
    WriteUsers[Write user to USERS]

    Cmd --> SendStart
    SendStart --> WriteUsers
```

**Send:** «Пришлите фото счетчика в чат, чтобы создать новую запись.»

**Write user to USERS** (записывается при старте).

---

### `/data`

```mermaid
flowchart TD
    Cmd(["/data"])
    Extract[Extract last 10 entries from RECORDS ordered by date DESC]
    SendData["Send:<br/>Ссылка на полную таблицу link_to_sheets<br/>Последние 10 записей:<br/>- name1: value1<br/>  Дата: date1<br/>  ...<br/>- name10: value10<br/>  Дата: date10"]

    Cmd --> Extract
    Extract --> SendData
```

**Send:**

> Ссылка на полную таблицу `<link_to_sheets>`
> Последние 10 записей:
> - `<name1>`: `<value1>`
>   Дата: `<date1>`
> ...
> - `<name10>`: `<value10>`
>   Дата: `<date10>`

---

### `/add_spot`

Sets state → `AddSpotForm.waiting_spot_data`.

```mermaid
flowchart TD
    Cmd(["/add_spot"])
    SendPrompt["Send: Введите данные нового счетчика в формате имя номер"]
    Receive["Receive input (state: waiting_spot_data)"]
    Valid{valid?}
    SendInvalid[Send: Неверный формат]
    WriteSpots[Write to SPOTS]
    ClearState[Clear state → IDLE]

    Cmd --> SendPrompt
    SendPrompt --> Receive
    Receive --> Valid
    Valid -->|Yes| WriteSpots
    Valid -->|No| SendInvalid
    SendInvalid --> Receive
    WriteSpots --> ClearState
```

**Send:** «Введите данные нового счетчика в формате `имя номер`.»

**Receive:** split into variables. If valid → write to SPOTS, clear state. If invalid → ask again (stay in `waiting_spot_data`).

---

### `/cancel`

Clears FSM state from any active state → returns to IDLE. No data is written.

```mermaid
flowchart TD
    Cmd(["/cancel"])
    HasState{active state?}
    Clear[Clear state → IDLE]
    SendCancelled[Send: Действие отменено]
    SendIdle[Send: Нет активного действия]

    Cmd --> HasState
    HasState -->|Yes| Clear
    Clear --> SendCancelled
    HasState -->|No| SendIdle
```

---

### `/sync`

```mermaid
flowchart TD
    Cmd(["/sync"])
    Fetch[Fetch all records from RECORDS joined with SPOTS and USERS]
    Write[Overwrite sheet row by row]
    SendSuccess[Send: Таблица синхронизирована]

    Cmd --> Fetch
    Fetch --> Write
    Write --> SendSuccess
```

**Send:** «Таблица синхронизирована.»

---

## To resolve

1. How to extract value from the photo? LLM?
2. How to properly cover the program with logs?
3. Is it possible to sync DB with google sheets? If not, is it possible to use google sheets as DB? If not, is it possible to output table of records in TG?
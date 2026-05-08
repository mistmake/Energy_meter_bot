# Process

## Rules

1. **Blue** — actions
2. **Gray** — texts of messages
3. **Yellow** — conditions
4. **Green** — logs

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
        int id PK
        string username
    }
```

### Example

Picked: «Боюс где две один».

Пример значений с фото: `26964.52`, `37290.37` (счётчики Меркурий 230 AR-03 R, спот «САША»).

---

## Main flow (обработка ввода)

```mermaid
flowchart TD
    Start([Start])
    Receive[Receive input]
    HasPhoto{If there is a photo}
    OneLine{If there is only one line with integer}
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

    WriteDB["Write to DB:<br/>- Get current data<br/>- Get user name, retrieve user_id<br/>- Write all data to new entry"]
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

    WriteDB --> SendSuccess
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

- Get current data
- Get user name, retrieve user_id
- Write all data to new entry

Лог: `Запись успешно сохранена`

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
    Extract[Extract first 10 entries from RECORDS]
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

```mermaid
flowchart TD
    Cmd(["/add_spot"])
    SendPrompt["Send: Введите данные нового счетчика в формате имя номер"]
    Receive["Receive: split into variables and write to SPOTS"]
    Valid{valid?}
    SendInvalid[Send: Неверный формат]
    StartOver[Start over]
    WriteSpots[Write to SPOTS]

    Cmd --> SendPrompt
    SendPrompt --> Receive
    Receive --> Valid
    Valid -->|Yes| WriteSpots
    Valid -->|No| SendInvalid
    SendInvalid --> StartOver
```

**Send:** «Введите данные нового счетчика в формате `имя номер`.»

**Receive:** split into variables and write to SPOTS.

- Если `valid?` → Yes: запись в SPOTS
- Если `valid?` → No: Send «Неверный формат» → Start over

---

## To resolve

1. How to extract value from the photo? LLM?
2. How to properly cover the program with logs?
3. Is it possible to sync DB with google sheets? If not, is it possible to use google sheets as DB? If not, is it possible to output table of records in TG?
# Деплой на DigitalOcean

## Сервер

- **IP:** 159.65.197.97
- **SSH порт:** 2222 (стандартный 22 заблокирован провайдером)
- **Директория бота:** `/opt/energy-meter-bot/`

## Первый деплой

### 1. Скопировать код

С ноута из папки проекта:

```bash
rsync -av -e "ssh -p 2222" --exclude='.venv' --exclude='.git' --exclude='__pycache__' ./ root@159.65.197.97:/opt/energy-meter-bot/
```

### 2. Скопировать секретные файлы

```bash
scp -P 2222 .env root@159.65.197.97:/opt/energy-meter-bot/
scp -P 2222 gcp-credentials.json root@159.65.197.97:/opt/energy-meter-bot/
```

### 3. Зайти на сервер

```bash
ssh -p 2222 root@159.65.197.97
```

### 4. Установить зависимости

```bash
cd /opt/energy-meter-bot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 5. Проверить запуск

```bash
python -m bot.main
```

Если бот отвечает в Telegram — всё OK. `Ctrl+C` для остановки.

### 6. Создать systemd-сервис

```bash
nano /etc/systemd/system/energy-meter-bot.service
```

Содержимое файла:

```ini
[Unit]
Description=Energy Meter Bot
After=network.target

[Service]
WorkingDirectory=/opt/energy-meter-bot
ExecStart=/opt/energy-meter-bot/.venv/bin/python -m bot.main
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

### 7. Запустить сервис

```bash
systemctl daemon-reload
systemctl enable energy-meter-bot
systemctl start energy-meter-bot
systemctl status energy-meter-bot
```

Статус `active (running)` — бот работает и будет автоматически перезапускаться.

---

## Обновление бота

После изменений в коде и `git commit`:

**Шаг 1 — загрузить изменения на сервер:**

```bash
rsync -av -e "ssh -p 2222" \                                                                                                                                                                         
    --exclude='.venv' --exclude='.git' --exclude='__pycache__' \                                                                                                                                         
    --exclude='bot.db' --exclude='bot.log' \                                                                                                                                                           
    --exclude='.env' --exclude='gcp-credentials.json' \                                                                                                                                                  
    --exclude='img/' --exclude='.idea' --exclude='.DS_Store' \
    ./ root@159.65.197.97:/opt/energy-meter-bot/ 
```

**Шаг 2 — перезапустить бота:**

```bash
ssh -p 2222 root@159.65.197.97 "systemctl restart energy-meter-bot"
```

---

## Полезные команды на сервере

```bash
# Статус бота
systemctl status energy-meter-bot

# Логи в реальном времени
journalctl -u energy-meter-bot -f

# Логи из файла
tail -f /opt/energy-meter-bot/bot.log

# Перезапуск
systemctl restart energy-meter-bot

# Остановить
systemctl stop energy-meter-bot
```
## Запустить локально
```bash
source .venv/bin/activate                                                                                        
python -m bot.main     
```

## Проверить, что бот не запущен локально

```bash
pgrep -fl "bot.main"
# если вывод пустой — не запущен
# если запущен — убить:
pkill -f "bot.main"
```

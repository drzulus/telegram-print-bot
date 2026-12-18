# Telegram Print Bot

Telegram-бот для печати документов и фотографий на сетевом принтере через **CUPS**.
Пользователь отправляет файл в чат, просматривает первую страницу, выбирает страницы,
копии и ориентацию — бот ставит задание в очередь, а отдельный воркер печатает его и
присылает уведомление о результате.

> ⚠️ **Безопасность:** токены и секреты НЕ хранятся в репозитории. Бот читает их из
> отдельного env-файла `/etc/telegram-print-bot.env` (права `0600`) через переменные окружения.

---

## Возможности

- 📄 **Печать документов** — PDF и офисные файлы (`.docx`, `.xlsx`, `.pptx`, `.odt` и т.д.)
  автоматически конвертируются в PDF через LibreOffice.
- 🖼️ **Печать фотографий** — изображения конвертируются в PDF.
- 👁️ **Предпросмотр** — показывается первая страница перед печатью.
- 📑 **Выбор страниц** — можно напечатать только нужные страницы.
- 🔢 **Количество копий** — выбирается перед печатью.
- 🔄 **Ориентация** — книжная (portrait) / альбомная (landscape).
- 📊 **Состояние принтера** — статус через IPP (`/status`).
- 🗂️ **Очередь и история** — просмотр очереди и истории заданий.
- ❌ **Отмена** — отмена текущего задания или конкретного задания из очереди.
- 🔒 **Контроль доступа** — печать только для разрешённых Telegram ID (`ALLOWED_USERS`).
- 🔔 **Уведомления** — воркер сообщает о взятии в работу, завершении и ошибках.
- ♻️ **Восстановление** — зависшие задания возвращаются в очередь, «сиротские» каталоги
  заданий очищаются.

---

## Команды бота

| Команда | Описание |
|---|---|
| `/start` | Главное меню и справка |
| `/status` | Состояние принтера (очередь CUPS, IPP, готовность) |
| `/queue` | Текущая очередь печати |
| `/history` | История заданий |
| `/cancel` | Отменить текущее задание |
| `/cancel ID` | Отменить задание из очереди по его ID |

Также бот принимает **документы** и **фотографии** напрямую в чат.

---

## Архитектура

| Файл | Назначение |
|------|---|
| `bot.py` | Telegram-бот: обработчики команд, загрузка файлов, inline-клавиатура, предпросмотр |
| `worker.py` | Воркер очереди: берёт задания, печатает через CUPS, шлёт уведомления |
| `print_queue.py` | Очередь на SQLite (схема, статусы: pending/printing/completed/failed/cancelled) |
| `printer.py` | Взаимодействие с принтером: статус по IPP, отправка на печать через `lp`, отмена |
| `converter.py` | Конвертация офисных документов и изображений в PDF (LibreOffice), масштабирование |
| `preview.py` | Рендер первой страницы PDF в PNG (`pdftoppm`) с учётом ориентации |
| `pages.py` | Подсчёт числа страниц PDF |
| `config.py` | Загрузка конфигурации и секретов из `/etc/telegram-print-bot.env` |
| `test_print.py` | Ручной тест печати |

**Стек:** Python 3.10+, `python-telegram-bot`, `Pillow`, `pypdf`, `python-dotenv`, CUPS, LibreOffice, poppler-utils.

**Поток печати:**
1. Пользователь отправляет файл → бот сохраняет его, конвертирует в PDF, ставит задание в очередь SQLite.
2. Бот показывает предпросмотр и кнопки (страницы / копии / ориентация).
3. Пользователь подтверждает → задание со статусом `pending`.
4. `worker.py` забирает задание (`printing`), печатает через CUPS (`lp`), ждёт завершения.
5. По итогам — `completed` / `failed` + уведомление в Telegram.

---

## Ручная установка

### 1. Системные зависимости (Debian / Ubuntu)

```bash
sudo apt-get update
sudo apt-get install -y \
    python3 python3-venv python3-pip git \
    cups cups-client cups-ipp-utils \
    poppler-utils \
    libreoffice
```

> `cups` — печать; `cups-ipp-utils` — утилита `ipptool` для статуса; `poppler-utils` —
> `pdftoppm` для предпросмотра; `libreoffice` — конвертация офисных файлов.

### 2. Клонирование репозитория

```bash
sudo git clone https://github.com/drzulus/telegram-print-bot.git /opt/telegram-print-bot
cd /opt/telegram-print-bot
```

### 3. Виртуальное окружение и зависимости Python

```bash
sudo python3 -m venv venv
sudo venv/bin/pip install --upgrade pip
sudo venv/bin/pip install -r requirements.txt
```

### 4. Файл конфигурации и секретов

Создай `/etc/telegram-print-bot.env` и выстави права `600`:

```bash
sudo tee /etc/telegram-print-bot.env > /dev/null <<'EOF'
TELEGRAM_BOT_TOKEN=1234567890:AAAA-your-real-token-here
ALLOWED_USERS=111111111,222222222
PRINTER_NAME=Pantum-M6507
PRINTER_IP=192.168.3.17
IPP_PORT=631
IPP_PATH=/ipp/print
TEMP_DIR=/opt/telegram-print-bot/jobs
MAX_FILE_SIZE=30
EOF
sudo chmod 600 /etc/telegram-print-bot.env
sudo chown root:root /etc/telegram-print-bot.env
```

| Переменная | Обязательна | Описание |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | ✅ | Токен бота от [@BotFather](https://t.me/BotFather) |
| `ALLOWED_USERS` | ✅ | Разрешённые Telegram ID через запятую |
| `PRINTER_NAME` | — | Имя очереди CUPS (по умолчанию `Pantum-M6507`) |
| `PRINTER_IP` | — | IP принтера (по умолчанию `192.168.3.17`) |
| `IPP_PORT` | — | Порт IPP (по умолчанию `631`) |
| `IPP_PATH` | — | Путь IPP (по умолчанию `/ipp/print`) |
| `TEMP_DIR` | — | Каталог временных заданий (по умолчанию `/opt/telegram-print-bot/jobs`) |
| `MAX_FILE_SIZE` | — | Лимит размера файла в МБ (по умолчанию `30`) |

> Токен бота можно получить у [@BotFather](https://t.me/BotFather),
> свои Telegram ID — у бота [@userinfobot](https://t.me/userinfobot).

### 5. Каталог заданий

```bash
sudo mkdir -p /opt/telegram-print-bot/jobs
```

### 6. systemd-сервисы

**`/etc/systemd/system/telegram-print-bot.service`:**

```ini
[Unit]
Description=Telegram Print Bot
After=network-online.target cups.service
Wants=network-online.target

[Service]
Type=simple
User=root
Group=root
WorkingDirectory=/opt/telegram-print-bot
Environment=PYTHONUNBUFFERED=1
ExecStart=/opt/telegram-print-bot/venv/bin/python3 /opt/telegram-print-bot/bot.py
Restart=always
RestartSec=5
TimeoutStopSec=30

[Install]
WantedBy=multi-user.target
```

**`/etc/systemd/system/telegram-print-worker.service`:**

```ini
[Unit]
Description=Telegram Print Queue Worker
After=network-online.target cups.service telegram-print-bot.service
Wants=network-online.target

[Service]
Type=simple
User=root
Group=root
WorkingDirectory=/opt/telegram-print-bot
Environment=PYTHONUNBUFFERED=1
ExecStart=/opt/telegram-print-bot/venv/bin/python3 /opt/telegram-print-bot/worker.py
Restart=always
RestartSec=5
TimeoutStopSec=30

[Install]
WantedBy=multi-user.target
```

### 7. Запуск

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now telegram-print-bot
sudo systemctl enable --now telegram-print-worker

# Проверка
systemctl status telegram-print-bot --no-pager
systemctl status telegram-print-worker --no-pager
sudo journalctl -u telegram-print-bot -n 30 --no-pager
```

---

## Установка скриптом

В репозитории есть `install.sh`, который автоматизирует шаги выше на чистом
**Ubuntu / Debian**: ставит системные зависимости, клонирует проект, создаёт venv,
генерирует systemd-юниты и запускает сервисы.

```bash
# На целевом сервере (запускать от root или через sudo)
sudo bash -c "$(curl -fsSL https://raw.githubusercontent.com/drzulus/telegram-print-bot/master/install.sh)"
```

Или локально после клонирования:

```bash
git clone https://github.com/drzulus/telegram-print-bot.git
cd telegram-print-bot
sudo bash install.sh
```

Скрипт спросит:
- **токен бота** (`TELEGRAM_BOT_TOKEN`),
- **разрешённые Telegram ID** (`ALLOWED_USERS`),
- при необходимости — параметры принтера (имя очереди, IP, порт, путь IPP).

Затем он создаст `/etc/telegram-print-bot.env` (права `600`), systemd-юниты и запустит
оба сервиса. Файл можно также передать заранее через переменные окружения, чтобы
избежать интерактива:

```bash
export TELEGRAM_BOT_TOKEN="123456:AAA..."
export ALLOWED_USERS="111111111,222222222"
sudo -E bash install.sh
```

---

## Структура данных

- **Очередь:** SQLite `print_queue.db` (создаётся автоматически) со статусами
  `pending → printing → completed/failed/cancelled`.
- **Каталог заданий:** `TEMP_DIR` (`/opt/telegram-print-bot/jobs`) — временные файлы
  заданий; сиротские каталоги очищаются воркером.

---

## Лицензия

Проект распространяется «как есть» без явной лицензии. Добавь файл `LICENSE`,
если нужна конкретная.

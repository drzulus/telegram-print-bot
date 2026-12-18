#!/usr/bin/env bash
#
# install.sh — автоматическая установка Telegram Print Bot на Ubuntu / Debian.
#
# Что делает:
#   1. ставит системные зависимости (CUPS, poppler-utils, libreoffice, python3-venv);
#   2. клонирует/обновляет репозиторий в /opt/telegram-print-bot;
#   3. создаёт виртуальное окружение и ставит Python-зависимости;
#   4. создаёт /etc/telegram-print-bot.env (права 600) и каталог заданий;
#   5. генерирует systemd-юниты для бота и воркера;
#   6. включает и запускает оба сервиса.
#
# Запуск:
#   sudo bash install.sh
# Или неинтерактивно, передав секреты через переменные окружения:
#   export TELEGRAM_BOT_TOKEN="123456:AAA..."
#   export ALLOWED_USERS="111111111,222222222"
#   sudo -E bash install.sh
#
# Опциональные переменные (иначе используются значения по умолчанию):
#   PRINTER_NAME, PRINTER_IP, IPP_PORT, IPP_PATH, TEMP_DIR, MAX_FILE_SIZE
#
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/drzulus/telegram-print-bot.git}"
INSTALL_DIR="${INSTALL_DIR:-/opt/telegram-print-bot}"
ENV_FILE="${ENV_FILE:-/etc/telegram-print-bot.env}"
BOT_SERVICE="telegram-print-bot.service"
WORKER_SERVICE="telegram-print-worker.service"

# --- Цветной вывод (если терминал поддерживает) ---
if [ -t 1 ]; then
  G="\033[0;32m"; Y="\033[0;33m"; R="\033[0;31m"; B="\033[0;34m"; N="\033[0m"
else
  G=""; Y=""; R=""; B=""; N=""
fi
info()  { echo -e "${B}[i]${N} $*"; }
ok()    { echo -e "${G}[+]${N} $*"; }
warn()  { echo -e "${Y}[!]${N} $*"; }
die()   { echo -e "${R}[x]${N} $*" >&2; exit 1; }

# --- 0. Проверки ---
if [ "$(id -u)" -ne 0 ]; then
  die "Запусти от root или через sudo: sudo bash install.sh"
fi

if ! grep -qiE '^(ID|ID_LIKE)=.*(debian|ubuntu)' /etc/os-release 2>/dev/null; then
  warn "Скрипт тестировался на Debian/Ubuntu. На других дистрибутивах команды могут отличаться."
fi

command -v apt-get >/dev/null 2>&1 || die "Не найден apt-get. Поддерживаются только Debian/Ubuntu."

# --- 1. Системные зависимости ---
info "Обновление списков пакетов и установка системных зависимостей..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq \
    python3 python3-venv python3-pip git \
    cups cups-client cups-ipp-utils \
    poppler-utils \
    libreoffice >/tmp/print-bot-install-apt.log 2>&1 \
    || { tail -20 /tmp/print-bot-install-apt.log; die "Ошибка установки системных пакетов (см. /tmp/print-bot-install-apt.log)"; }
ok "Системные зависимости установлены."

# Проверка ключевых утилит
for bin in lp lpstat ipptool pdftoppm libreoffice; do
  command -v "$bin" >/dev/null 2>&1 || warn "Утилита '$bin' не найдена в PATH — печать/конвертация могут не работать."
done

# --- 2. Клонирование / обновление репозитория ---
if [ -d "$INSTALL_DIR/.git" ]; then
  info "Каталог $INSTALL_DIR уже существует — выполняю git pull..."
  git -C "$INSTALL_DIR" pull --ff-only || warn "git pull не удался, использую текущую версию."
else
  info "Клонирование репозитория в $INSTALL_DIR..."
  git clone "$REPO_URL" "$INSTALL_DIR" || die "Не удалось клонировать $REPO_URL"
fi
ok "Репозиторий готов: $INSTALL_DIR"

# --- 3. Виртуальное окружение и Python-зависимости ---
if [ ! -x "$INSTALL_DIR/venv/bin/python3" ]; then
  info "Создание виртуального окружения..."
  python3 -m venv "$INSTALL_DIR/venv"
fi
info "Установка Python-зависимостей..."
"$INSTALL_DIR/venv/bin/pip" install --upgrade pip -q
"$INSTALL_DIR/venv/bin/pip" install -r "$INSTALL_DIR/requirements.txt" -q \
    || die "Ошибка установки Python-зависимостей."
ok "Python-окружение готово."

# --- 4. Каталог заданий ---
DEFAULT_TEMP="$INSTALL_DIR/jobs"
mkdir -p "${TEMP_DIR:-$DEFAULT_TEMP}"
ok "Каталог заданий готов."

# --- 5. Файл конфигурации и секретов ---
if [ -f "$ENV_FILE" ]; then
  warn "$ENV_FILE уже существует — пропускаю создание (удали файл вручную, чтобы пересоздать)."
else
  info "Настройка конфигурации ($ENV_FILE)..."

  # Токен бота — обязателен
  if [ -z "${TELEGRAM_BOT_TOKEN:-}" ]; then
    read -r -p "Токен бота (TELEGRAM_BOT_TOKEN, от @BotFather): " TELEGRAM_BOT_TOKEN
  fi
  [ -n "${TELEGRAM_BOT_TOKEN:-}" ] || die "TELEGRAM_BOT_TOKEN не задан."

  # Разрешённые пользователи — обязательны
  if [ -z "${ALLOWED_USERS:-}" ]; then
    read -r -p "Разрешённые Telegram ID через запятую (ALLOWED_USERS): " ALLOWED_USERS
  fi
  [ -n "${ALLOWED_USERS:-}" ] || die "ALLOWED_USERS не задан."

  # Параметры принтера — со значениями по умолчанию
  PRINTER_NAME="${PRINTER_NAME:-Pantum-M6507}"
  PRINTER_IP="${PRINTER_IP:-192.168.3.17}"
  IPP_PORT="${IPP_PORT:-631}"
  IPP_PATH="${IPP_PATH:-/ipp/print}"
  MAX_FILE_SIZE="${MAX_FILE_SIZE:-30}"

  cat > "$ENV_FILE" <<EOF
TELEGRAM_BOT_TOKEN=${TELEGRAM_BOT_TOKEN}
ALLOWED_USERS=${ALLOWED_USERS}
PRINTER_NAME=${PRINTER_NAME}
PRINTER_IP=${PRINTER_IP}
IPP_PORT=${IPP_PORT}
IPP_PATH=${IPP_PATH}
TEMP_DIR=${TEMP_DIR:-$DEFAULT_TEMP}
MAX_FILE_SIZE=${MAX_FILE_SIZE}
EOF
  chmod 600 "$ENV_FILE"
  chown root:root "$ENV_FILE"
  ok "Конфигурация создана: $ENV_FILE (права 600)."
fi

# --- 6. systemd-юниты ---
info "Создание systemd-юнитов..."

cat > "/etc/systemd/system/$BOT_SERVICE" <<EOF
[Unit]
Description=Telegram Print Bot
After=network-online.target cups.service
Wants=network-online.target

[Service]
Type=simple
User=root
Group=root
WorkingDirectory=$INSTALL_DIR
Environment=PYTHONUNBUFFERED=1
ExecStart=$INSTALL_DIR/venv/bin/python3 $INSTALL_DIR/bot.py
Restart=always
RestartSec=5
TimeoutStopSec=30

[Install]
WantedBy=multi-user.target
EOF

cat > "/etc/systemd/system/$WORKER_SERVICE" <<EOF
[Unit]
Description=Telegram Print Queue Worker
After=network-online.target cups.service $BOT_SERVICE
Wants=network-online.target

[Service]
Type=simple
User=root
Group=root
WorkingDirectory=$INSTALL_DIR
Environment=PYTHONUNBUFFERED=1
ExecStart=$INSTALL_DIR/venv/bin/python3 $INSTALL_DIR/worker.py
Restart=always
RestartSec=5
TimeoutStopSec=30

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
ok "systemd-юниты созданы."

# --- 7. Запуск сервисов ---
info "Включение и запуск сервисов..."
systemctl enable --now "$BOT_SERVICE" >/dev/null 2>&1 || die "Не удалось запустить $BOT_SERVICE"
systemctl enable --now "$WORKER_SERVICE" >/dev/null 2>&1 || die "Не удалось запустить $WORKER_SERVICE"
ok "Сервисы запущены."

# --- 8. Итог ---
echo
echo -e "${G}============================================${N}"
echo -e "${G}  Установка завершена успешно!${N}"
echo -e "${G}============================================${N}"
echo
echo "Проверка статуса:"
systemctl is-active "$BOT_SERVICE" >/dev/null 2>&1 \
  && echo -e "  ${G}●${N} $BOT_SERVICE — активен" \
  || echo -e "  ${R}●${N} $BOT_SERVICE — НЕ активен (см. journalctl -u $BOT_SERVICE)"
systemctl is-active "$WORKER_SERVICE" >/dev/null 2>&1 \
  && echo -e "  ${G}●${N} $WORKER_SERVICE — активен" \
  || echo -e "  ${R}●${N} $WORKER_SERVICE — НЕ активен (см. journalctl -u $WORKER_SERVICE)"

echo
echo "Полезные команды:"
echo "  systemctl status $BOT_SERVICE --no-pager"
echo "  systemctl status $WORKER_SERVICE --no-pager"
echo "  journalctl -u $BOT_SERVICE -n 30 --no-pager"
echo "  journalctl -u $WORKER_SERVICE -n 30 --no-pager"
echo
echo "Не забудь добавить принтер в CUPS и проверить его: lpstat -p -d"

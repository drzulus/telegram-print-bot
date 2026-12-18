import os

from dotenv import load_dotenv


ENV_FILE = "/etc/telegram-print-bot.env"

load_dotenv(ENV_FILE)


BOT_TOKEN = os.getenv(
    "TELEGRAM_BOT_TOKEN",
    ""
).strip()


PRINTER_NAME = os.getenv(
    "PRINTER_NAME",
    "Pantum-M6507"
).strip()


PRINTER_IP = os.getenv(
    "PRINTER_IP",
    "192.168.3.17"
).strip()


IPP_PORT = int(
    os.getenv(
        "IPP_PORT",
        "631"
    )
)


IPP_PATH = os.getenv(
    "IPP_PATH",
    "/ipp/print"
).strip()


TEMP_DIR = os.getenv(
    "TEMP_DIR",
    "/opt/telegram-print-bot/jobs"
).strip()


MAX_FILE_SIZE = int(
    os.getenv(
        "MAX_FILE_SIZE",
        "30"
    )
) * 1024 * 1024


allowed_users = os.getenv(
    "ALLOWED_USERS",
    ""
).strip()


if allowed_users:

    ALLOWED_USERS = []

    for item in allowed_users.split(","):

        item = item.strip()

        if not item:
            continue

        try:
            ALLOWED_USERS.append(
                int(item)
            )

        except ValueError:
            pass

else:

    ALLOWED_USERS = []

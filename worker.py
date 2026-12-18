import os
import time
import shutil
import logging
import json
import urllib.request
import urllib.error
import html
from pathlib import Path


from print_queue import (
    init_db,
    get_queue,
    get_next_job,
    get_job,
    mark_printing,
    mark_completed,
    mark_failed,
    mark_cancelled,
    recover_stuck_jobs
)


from converter import (
    scale_label,
    scale_pdf
)

from printer import (
    printer_ready,
    print_file,
    is_cups_job_active
)


from config import (
    BOT_TOKEN,
    TEMP_DIR
)


logging.basicConfig(
    level=logging.INFO,

    format=(
        "%(asctime)s "
        "[%(levelname)s] "
        "%(message)s"
    )
)


logger = logging.getLogger(
    "telegram-print-worker"
)


CHECK_INTERVAL = 5

PRINT_TIMEOUT = 600

CLEANUP_INTERVAL = 6 * 3600

ORPHAN_MAX_AGE_HOURS = 24


def send_telegram_message(
    chat_id,
    text
):

    if not BOT_TOKEN:

        logger.warning(
            "BOT_TOKEN не задан. "
            "Уведомление не отправлено."
        )

        return False

    if not chat_id:

        logger.warning(
            "chat_id отсутствует. "
            "Уведомление не отправлено."
        )

        return False

    url = (
        "https://api.telegram.org/bot"
        f"{BOT_TOKEN}/sendMessage"
    )

    payload = {

        "chat_id":
            chat_id,

        "text":
            text,

        "parse_mode":
            "HTML"
    }

    data = json.dumps(
        payload
    ).encode(
        "utf-8"
    )

    request = urllib.request.Request(
        url,

        data=data,

        headers={
            "Content-Type":
                "application/json"
        },

        method="POST"
    )

    try:

        with urllib.request.urlopen(
            request,
            timeout=15
        ) as response:

            response.read()

        return True

    except Exception:

        logger.exception(
            "Не удалось отправить "
            "уведомление Telegram."
        )

        return False


def notify_printing(
    job
):

    filename = html.escape(
        job["filename"]
    )

    pages = (
        html.escape(job["pages"])
        if job["pages"]
        else
        "Все"
    )

    text = (

        "🟡 <b>Печатается</b>\n\n"

        f"🆔 Задание: #{job['id']}\n"

        f"📄 {filename}\n"

        f"📑 Страницы: {pages}\n"

        f"📚 Копии: {job['copies']}\n"

        f"🔍 Масштаб: {scale_label(job['scale'] if 'scale' in job.keys() else 100, job['scale_mode'] if 'scale_mode' in job.keys() else 'percent')}\n"
    )

    send_telegram_message(
        job["chat_id"]
        or job["telegram_user_id"],

        text
    )


def notify_completed(
    job
):

    filename = html.escape(
        job["filename"]
    )

    text = (

        "✅ <b>Напечатано</b>\n\n"

        f"🆔 Задание: #{job['id']}\n"

        f"📄 {filename}\n"

        "Принтер завершил обработку "
        "задания."
    )

    send_telegram_message(
        job["chat_id"]
        or job["telegram_user_id"],

        text
    )


def notify_failed(
    job,
    error
):

    filename = html.escape(
        job["filename"]
    )

    error_text = html.escape(
        str(error)
    )

    text = (

        "❌ <b>Ошибка печати</b>\n\n"

        f"🆔 Задание: #{job['id']}\n"

        f"📄 {filename}\n\n"

        f"<code>{error_text}</code>"
    )

    send_telegram_message(
        job["chat_id"]
        or job["telegram_user_id"],

        text
    )


def notify_cancelled(
    job
):

    filename = html.escape(
        job["filename"]
    )

    text = (

        "❌ <b>Печать отменена</b>\n\n"

        f"🆔 Задание: #{job['id']}\n"

        f"📄 {filename}"
    )

    send_telegram_message(
        job["chat_id"]
        or job["telegram_user_id"],

        text
    )


def cleanup_job_file(
    job
):

    try:

        job_dir = os.path.dirname(
            job["file_path"]
        )

        if os.path.isdir(
            job_dir
        ):

            shutil.rmtree(
                job_dir,
                ignore_errors=True
            )

    except Exception:

        logger.exception(
            "Не удалось удалить "
            "временные файлы "
            "задания #%s",
            job["id"]
        )


def wait_for_cups_job(
    job_id,
    cups_job_id
):

    if not cups_job_id:

        # Если CUPS не вернул ID,
        # считаем отправку успешной.

        return True, None


    started = time.time()


    while True:

        # Проверяем, не отменил ли пользователь
        # задание через Telegram.

        current_job = get_job(
            job_id
        )

        if current_job:

            if current_job["status"] == "cancelled":

                logger.info(
                    "Задание #%s отменено пользователем.",
                    job_id
                )

                return (
                    False,
                    "cancelled"
                )


        # Проверяем, осталось ли задание
        # в очереди CUPS.

        active = is_cups_job_active(
            cups_job_id
        )


        if not active:

            # Задание исчезло из очереди CUPS.
            # Это означает, что CUPS его обработал.

            return True, None


        if (
            time.time()
            - started
            > PRINT_TIMEOUT
        ):

            return (
                False,
                "Истекло время ожидания "
                "завершения задания CUPS."
            )


        time.sleep(
            2
        )


def process_job(
    job
):

    job_id = job["id"]


    logger.info(
        "Обработка задания #%s: %s",
        job_id,
        job["filename"]
    )


    # ---------------------------------------------------------
    # Проверяем принтер
    # ---------------------------------------------------------

    ready, error = printer_ready()


    if not ready:

        logger.warning(
            "Принтер не готов: %s",
            error
        )

        # Оставляем pending.
        return False


    # ---------------------------------------------------------
    # Перед печатью ещё раз проверяем,
    # не было ли задание отменено.
    # ---------------------------------------------------------

    current_job = get_job(
        job_id
    )

    if not current_job:

        return True


    if current_job["status"] != "pending":

        return True


    try:

        scale = job["scale"] if "scale" in job.keys() else 100

        scale_mode = (
            job["scale_mode"]
            if "scale_mode" in job.keys()
            else "percent"
        )

        # Та же функция и те же параметры, что использует
        # предпросмотр в боте, поэтому превью совпадает
        # с тем, что уйдёт на принтер.
        print_path = scale_pdf(
            job["file_path"],
            scale,
            os.path.join(
                os.path.dirname(job["file_path"]),
                f"print_scale_{job['id']}.pdf"
            ),
            job["orientation"],
            scale_mode
        )

        result = print_file(
            print_path,

            job["copies"],

            job["pages"],

            job["orientation"]
        )


        cups_job_id = (
            result["cups_job_id"]
        )


        logger.info(
            "Задание #%s отправлено в CUPS: %s",
            job_id,
            result["output"]
        )


        # -----------------------------------------------------
        # Переводим в printing
        # -----------------------------------------------------

        mark_printing(
            job_id,
            cups_job_id
        )


        # -----------------------------------------------------
        # Обновляем объект job после записи в БД
        # -----------------------------------------------------

        job = get_job(
            job_id
        )


        # -----------------------------------------------------
        # Уведомляем пользователя
        # -----------------------------------------------------

        notify_printing(
            job
        )


        # -----------------------------------------------------
        # Ждём фактического завершения
        # -----------------------------------------------------

        success, wait_error = wait_for_cups_job(
            job_id,
            cups_job_id
        )


        # -----------------------------------------------------
        # Если пользователь отменил задание
        # -----------------------------------------------------

        if wait_error == "cancelled":

            cleanup_job_file(
                job
            )

            return True


        if not success:

            raise RuntimeError(
                wait_error
            )


        # -----------------------------------------------------
        # Успешно завершено
        # -----------------------------------------------------

        mark_completed(
            job_id
        )


        logger.info(
            "Задание #%s успешно завершено.",
            job_id
        )


        notify_completed(
            job
        )


        cleanup_job_file(
            job
        )


        return True


    except Exception as e:

        logger.exception(
            "Ошибка печати задания #%s",
            job_id
        )


        # Получаем актуальное состояние.
        current_job = get_job(
            job_id
        )


        if current_job:

            if current_job["status"] == "cancelled":

                cleanup_job_file(
                    current_job
                )

                return True


        mark_failed(
            job_id,
            e
        )


        notify_failed(
            job,
            e
        )


        cleanup_job_file(
            job
        )


        return True


def cleanup_orphan_job_dirs(
    max_age_hours=ORPHAN_MAX_AGE_HOURS
):
    """Удалить каталоги в TEMP_DIR, которых нет
    среди активных заданий и которые старше
    max_age_hours."""

    temp_root = Path(TEMP_DIR)

    if not temp_root.is_dir():
        return

    cutoff = time.time() - (
        max_age_hours * 3600
    )

    # Каталоги заданий, которые ещё в работе.
    active_paths = set()

    try:
        for job in get_queue():
            file_path = job["file_path"]

            if not file_path:
                continue

            active_paths.add(
                Path(file_path)
                .parent
                .resolve()
            )
    except Exception:
        logger.exception(
            "Не удалось прочитать активные "
            "задания для очистки."
        )
        return

    removed = 0

    for item in temp_root.iterdir():

        try:
            if not item.is_dir():
                continue

            # Не трогаем то, что в работе.
            if item.resolve() in active_paths:
                continue

            if item.stat().st_mtime >= cutoff:
                continue

            shutil.rmtree(
                item,
                ignore_errors=True
            )

            removed += 1

            logger.info(
                "Удалён сиротский каталог: %s",
                item
            )

        except Exception:
            logger.exception(
                "Не удалось проверить или "
                "удалить %s",
                item
            )

    if removed:
        logger.info(
            "Очистка jobs/: удалено %s "
            "каталогов.",
            removed
        )


def main():

    init_db()


    cleanup_orphan_job_dirs()


    # Если worker был убит во время печати,
    # возвращаем задание обратно в pending.

    recover_stuck_jobs()


    logger.info(
        "Telegram Print Worker запущен."
    )


    last_cleanup = time.time()


    while True:

        try:

            # Периодическая очистка
            # старых каталогов.
            if (
                time.time()
                - last_cleanup
                >= CLEANUP_INTERVAL
            ):
                cleanup_orphan_job_dirs()

                last_cleanup = time.time()

            job = get_next_job()


            if job is None:

                time.sleep(
                    CHECK_INTERVAL
                )

                continue


            processed = process_job(
                job
            )


            if not processed:

                # Принтер временно недоступен.
                # Оставляем pending.

                time.sleep(
                    10
                )


        except KeyboardInterrupt:

            logger.info(
                "Worker остановлен."
            )

            break


        except Exception:

            logger.exception(
                "Критическая ошибка worker."
            )

            time.sleep(
                10
            )


if __name__ == "__main__":

    main()

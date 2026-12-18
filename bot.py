import os
import re
import uuid
import shutil
import asyncio

from pathlib import Path


from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto
)


from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters
)


from config import (
    BOT_TOKEN,
    TEMP_DIR,
    MAX_FILE_SIZE,
    ALLOWED_USERS
)


from converter import (
    prepare_file,
    scale_pdf,
    scale_label
)


from preview import (
    render_first_page
)


from pages import (
    get_page_count
)


from printer import (
    printer_status,
    printer_ready,
    cancel_print_job
)


from print_queue import (
    init_db,
    add_job,
    get_queue,
    get_user_jobs,
    get_cancelable_job,
    get_job,
    mark_cancelled
)


JOBS = {}


SUPPORTED_EXTENSIONS = {

    ".pdf",

    ".doc",
    ".docx",

    ".xls",
    ".xlsx",

    ".ppt",
    ".pptx",

    ".odt",
    ".ods",
    ".odp",

    ".rtf",
    ".csv",

    ".jpg",
    ".jpeg",
    ".png"
}


def user_allowed(
    user_id
):

    if not ALLOWED_USERS:

        return True

    return user_id in ALLOWED_USERS


def create_job_dir():

    job_id = uuid.uuid4().hex[:12]

    path = os.path.join(
        TEMP_DIR,
        job_id
    )

    os.makedirs(
        path,
        exist_ok=True
    )

    return (
        job_id,
        path
    )


def cleanup_job(
    job_id
):

    job = JOBS.pop(
        job_id,
        None
    )

    if not job:

        return

    shutil.rmtree(
        job["dir"],
        ignore_errors=True
    )


def orientation_text(
    orientation
):

    if orientation == "portrait":

        return "📄 Книжная"

    return "📑 Альбомная"


def build_keyboard(
    job
):

    keyboard = [

        [

            InlineKeyboardButton(
                "📄 Книжная",
                callback_data=(
                    f"ori:"
                    f"{job['id']}:"
                    f"portrait"
                )
            ),

            InlineKeyboardButton(
                "📑 Альбомная",
                callback_data=(
                    f"ori:"
                    f"{job['id']}:"
                    f"landscape"
                )
            )

        ],

        [

            InlineKeyboardButton(
                "➖",
                callback_data=(
                    f"copy:"
                    f"{job['id']}:"
                    f"-1"
                )
            ),

            InlineKeyboardButton(
                f"Копии: {job['copies']}",
                callback_data="noop"
            ),

            InlineKeyboardButton(
                "➕",
                callback_data=(
                    f"copy:"
                    f"{job['id']}:"
                    f"1"
                )
            )

        ],

        [

            InlineKeyboardButton(
                "50%",
                callback_data=f"scale:{job['id']}:50"
            ),
            InlineKeyboardButton(
                "75%",
                callback_data=f"scale:{job['id']}:75"
            ),
            InlineKeyboardButton(
                "100%",
                callback_data=f"scale:{job['id']}:100"
            )

        ],

        [

            InlineKeyboardButton(
                "125%",
                callback_data=f"scale:{job['id']}:125"
            ),
            InlineKeyboardButton(
                "150%",
                callback_data=f"scale:{job['id']}:150"
            ),
            InlineKeyboardButton(
                "200%",
                callback_data=f"scale:{job['id']}:200"
            )

        ],

        [

            InlineKeyboardButton(
                "📄 Вписать A4",
                callback_data=f"scale:{job['id']}:fit"
            ),

            InlineKeyboardButton(
                "🖼 Заполнить A4",
                callback_data=f"scale:{job['id']}:fill"
            )

        ],

        [

            InlineKeyboardButton(
                "📄 Все страницы",
                callback_data=(
                    f"pages:"
                    f"{job['id']}:"
                    f"all"
                )
            )

        ],

        [

            InlineKeyboardButton(
                "🔢 Диапазон",
                callback_data=(
                    f"pages:"
                    f"{job['id']}:"
                    f"range"
                )
            ),

            InlineKeyboardButton(
                "🔢 Отдельные",
                callback_data=(
                    f"pages:"
                    f"{job['id']}:"
                    f"list"
                )
            )

        ],

        [

            InlineKeyboardButton(
                "🖨 ПЕЧАТЬ",
                callback_data=(
                    f"print:"
                    f"{job['id']}"
                )
            ),

            InlineKeyboardButton(
                "❌ ОТМЕНА",
                callback_data=(
                    f"cancel:"
                    f"{job['id']}"
                )
            )

        ]

    ]

    return InlineKeyboardMarkup(
        keyboard
    )


def job_text(
    job
):

    pages = (
        job["pages"]
        if job["pages"]
        else "Все"
    )

    return (

        f"📄 <b>{job['filename']}</b>\n\n"

        f"📑 Страниц в документе: "
        f"{job['page_count']}\n"

        f"📄 Страницы: {pages}\n"

        f"📐 Ориентация: "
        f"{orientation_text(job['orientation'])}\n"

        f"📚 Копии: {job['copies']}\n"

        f"🔍 Масштаб: "
        f"{scale_label(job.get('scale', 100), job.get('scale_mode', 'percent'))}\n\n"

        "Выберите параметры печати."
    )


async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    if not user_allowed(
        update.effective_user.id
    ):

        await update.message.reply_text(
            "⛔ Доступ запрещён."
        )

        return


    await update.message.reply_text(

        "🖨 <b>Telegram Print Bot</b>\n\n"

        "Отправьте мне файл.\n\n"

        "<b>Поддерживаются:</b>\n"
        "PDF, DOC, DOCX\n"
        "XLS, XLSX\n"
        "PPT, PPTX\n"
        "ODT, ODS, ODP\n"
        "RTF, CSV\n"
        "JPG, JPEG, PNG\n\n"

        "<b>Перед печатью можно:</b>\n"
        "• посмотреть первую страницу\n"
        "• выбрать страницы\n"
        "• выбрать количество копий\n"
        "• выбрать книжную/альбомную ориентацию\n\n"

        "<b>Команды:</b>\n"
        "/status — состояние принтера\n"
        "/queue — очередь печати\n"
        "/history — история\n"
        "/cancel — отменить текущее задание\n"
        "/cancel ID — отменить задание из очереди",

        parse_mode="HTML"
    )


async def status_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    if not user_allowed(
        update.effective_user.id
    ):

        return


    status = await asyncio.to_thread(
        printer_status
    )


    if not status["network"]:

        await update.message.reply_text(

            "🖨 <b>Pantum M6507</b>\n\n"

            "🔴 Сеть: недоступен\n"
            "🔴 IPP: недоступен\n\n"

            "IP: 192.168.3.17\n"
            "IPP: 192.168.3.17:631",

            parse_mode="HTML"
        )

        return


    state_map = {

        "idle":
            "🟢 Готов",

        "processing":
            "🟡 Печатает",

        "stopped":
            "🔴 Остановлен"
    }


    state = state_map.get(

        status["state"],

        status["state"]
    )


    ipp = (

        "🟢 доступен"

        if status["ipp"]

        else

        "🔴 недоступен"
    )


    accepting = (

        "🟢 да"

        if status["accepting_jobs"]

        else

        "🔴 нет"
    )


    toner = (

        f"{status['toner']}%"

        if status["toner"] is not None

        else

        "неизвестно"
    )


    queue = (

        str(status["queue"])

        if status["queue"] is not None

        else

        "неизвестно"
    )


    model = (

        status["model"]

        or

        "Pantum"
    )


    media = (

        status["media_ready"]

        or

        "неизвестно"
    )


    text = (

        "🖨 <b>Pantum M6507</b>\n\n"

        f"📦 Модель: {model}\n"

        "📡 Сеть: 🟢 доступен\n"

        f"🔌 IPP: {ipp}\n"

        f"⚙️ Состояние: {state}\n"

        f"📥 Приём заданий: {accepting}\n\n"

        f"🖤 Тонер: {toner}\n"

        f"📄 Бумага: {media}\n"

        f"📑 Очередь CUPS: {queue}\n\n"

        "IP: 192.168.3.17\n"
        "IPP: 192.168.3.17:631"
    )


    await update.message.reply_text(

        text,

        parse_mode="HTML"
    )


async def queue_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    if not user_allowed(
        update.effective_user.id
    ):

        return


    rows = await asyncio.to_thread(
        get_queue
    )


    if not rows:

        await update.message.reply_text(

            "🖨 <b>Очередь печати пуста.</b>",

            parse_mode="HTML"
        )

        return


    lines = [

        "🖨 <b>Очередь печати</b>\n"

    ]


    for row in rows:

        if row["status"] == "printing":

            status = "🟡 Печатается"

        else:

            status = "⏳ Ожидает"


        username = (

            row["telegram_username"]

            or

            str(
                row["telegram_user_id"]
            )
        )


        lines.append(

            f"<b>#{row['id']}</b> "
            f"{status}\n"

            f"👤 {username}\n"

            f"📄 {row['filename']}\n"

            f"📑 Страницы: "
            f"{row['pages'] or 'Все'}\n"

            f"📚 Копии: "
            f"{row['copies']}\n"

            f"🔍 Масштаб: "
            f"{scale_label(row['scale'] if 'scale' in row.keys() else 100, row['scale_mode'] if 'scale_mode' in row.keys() else 'percent')}\n"

            f"📐 "
            f"{orientation_text(row['orientation'])}\n"

            f"❌ Отмена: "
            f"<code>/cancel {row['id']}</code>\n"

        )


    await update.message.reply_text(

        "\n".join(lines),

        parse_mode="HTML"
    )


async def history_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    if not user_allowed(
        update.effective_user.id
    ):

        return


    rows = await asyncio.to_thread(

        get_user_jobs,

        update.effective_user.id
    )


    if not rows:

        await update.message.reply_text(

            "📚 История печати пуста."

        )

        return


    status_map = {

        "pending":
            "⏳ ожидает",

        "printing":
            "🟡 печатается",

        "completed":
            "✅ напечатано",

        "failed":
            "❌ ошибка",

        "cancelled":
            "❌ отменено"
    }


    lines = [

        "📚 <b>История печати</b>\n"

    ]


    for row in rows:

        status = status_map.get(

            row["status"],

            row["status"]
        )


        lines.append(

            f"<b>#{row['id']}</b> "
            f"{status}\n"

            f"📄 {row['filename']}\n"

            f"📑 Страницы: "
            f"{row['pages'] or 'Все'}\n"

            f"📚 Копий: "
            f"{row['copies']}\n"

            f"📅 {row['created_at']}\n"

        )

        if row["error"]:

            lines.append(

                f"⚠️ "
                f"<code>{row['error']}</code>\n"
            )


    await update.message.reply_text(

        "\n".join(lines),

        parse_mode="HTML"
    )


async def cancel_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    user_id = (
        update.effective_user.id
    )


    if not user_allowed(
        user_id
    ):

        return


    # ---------------------------------------------------------
    # /cancel 27
    # ---------------------------------------------------------

    if context.args:

        try:

            queue_id = int(
                context.args[0]
            )

        except ValueError:

            await update.message.reply_text(

                "❌ Неверный ID задания.\n\n"

                "Пример:\n"
                "<code>/cancel 27</code>",

                parse_mode="HTML"
            )

            return


        job = await asyncio.to_thread(

            get_cancelable_job,

            queue_id,

            user_id
        )


        if not job:

            await update.message.reply_text(

                f"❌ Задание #{queue_id} "
                "не найдено, уже завершено "
                "или принадлежит другому пользователю."

            )

            return


        # -----------------------------------------------------
        # Если задание уже печатается,
        # пытаемся отменить его в CUPS.
        # -----------------------------------------------------

        if job["status"] == "printing":

            cups_job_id = (
                job["cups_job_id"]
            )

            if cups_job_id:

                success, error = await asyncio.to_thread(

                    cancel_print_job,

                    cups_job_id

                )

                if not success:

                    await update.message.reply_text(

                        "❌ Не удалось отменить "
                        "задание в CUPS.\n\n"

                        f"<code>{error}</code>",

                        parse_mode="HTML"
                    )

                    return


            await asyncio.to_thread(

                mark_cancelled,

                queue_id,

                "Отменено пользователем."
            )


            await update.message.reply_text(

                f"❌ Задание #{queue_id} "
                "отменено."

            )

            return


        # -----------------------------------------------------
        # pending
        # -----------------------------------------------------

        await asyncio.to_thread(

            mark_cancelled,

            queue_id,

            "Отменено пользователем."
        )


        # Удаляем временный каталог.

        file_path = job["file_path"]

        job_dir = os.path.dirname(
            file_path
        )

        shutil.rmtree(
            job_dir,
            ignore_errors=True
        )


        await update.message.reply_text(

            f"❌ Задание #{queue_id} "
            "удалено из очереди."

        )

        return


    # ---------------------------------------------------------
    # Просто /cancel
    # ---------------------------------------------------------

    for job_id, job in list(
        JOBS.items()
    ):

        if job["user_id"] == user_id:

            cleanup_job(
                job_id
            )


            await update.message.reply_text(

                "❌ Текущее задание отменено."

            )

            return


    await update.message.reply_text(

        "Нет активного задания.\n\n"

        "Для отмены задания из очереди:\n"

        "<code>/cancel ID</code>\n\n"

        "Например:\n"

        "<code>/cancel 27</code>",

        parse_mode="HTML"

    )


async def process_file(
    update,
    filename,
    job_id,
    job_dir
):

    job = JOBS[job_id]


    message = await update.message.reply_text(

        "⏳ Обрабатываю файл..."

    )


    try:

        pdf_file = await asyncio.to_thread(

            prepare_file,

            filename,

            "portrait"
        )


        job["pdf"] = pdf_file


        page_count = await asyncio.to_thread(

            get_page_count,

            pdf_file
        )


        job["page_count"] = page_count


        if page_count < 1:

            raise RuntimeError(

                "Документ не содержит страниц."

            )


        preview = await asyncio.to_thread(

            render_first_page,

            pdf_file,

            job_dir,

            "portrait"
        )


        await message.delete()


        with open(
            preview,
            "rb"
        ) as photo:

            await update.message.reply_photo(

                photo=photo,

                caption=job_text(job),

                parse_mode="HTML",

                reply_markup=build_keyboard(job)
            )


    except Exception as e:

        cleanup_job(
            job_id
        )


        await message.edit_text(

            "❌ <b>Ошибка обработки файла</b>\n\n"

            f"<code>{str(e)}</code>",

            parse_mode="HTML"
        )


async def handle_document(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    user_id = (
        update.effective_user.id
    )


    if not user_allowed(
        user_id
    ):

        await update.message.reply_text(

            "⛔ Доступ запрещён."

        )

        return


    document = (
        update.message.document
    )


    if not document:

        return


    if (

        document.file_size

        and

        document.file_size > MAX_FILE_SIZE

    ):

        await update.message.reply_text(

            "❌ Файл слишком большой.\n\n"

            f"Максимальный размер: "

            f"{MAX_FILE_SIZE // 1024 // 1024} МБ"

        )

        return


    filename = (

        document.file_name

        or

        "file"

    )


    ext = Path(
        filename
    ).suffix.lower()


    if ext not in SUPPORTED_EXTENSIONS:

        await update.message.reply_text(

            "❌ Этот тип файла "
            "не поддерживается.\n\n"

            "Поддерживаются:\n"

            "PDF, DOC, DOCX,\n"
            "XLS, XLSX,\n"
            "PPT, PPTX,\n"
            "ODT, ODS, ODP,\n"
            "RTF, CSV,\n"
            "JPG, JPEG, PNG."

        )

        return


    job_id, job_dir = (
        create_job_dir()
    )


    local_file = os.path.join(

        job_dir,

        filename
    )


    job = {

        "id":
            job_id,

        "user_id":
            user_id,

        "dir":
            job_dir,

        "filename":
            filename,

        "file":
            local_file,

        "pdf":
            None,

        "page_count":
            0,

        "pages":
            None,

        "copies":
            1,

        "orientation":
            "portrait",

        "scale":
            100,

        "scale_mode":
            "percent",

        "queue_id":
            None
    }


    JOBS[job_id] = job


    try:

        tg_file = await document.get_file()


        await tg_file.download_to_drive(

            local_file

        )


    except Exception as e:

        cleanup_job(
            job_id
        )


        await update.message.reply_text(

            f"❌ Ошибка загрузки файла:\n"

            f"{e}"

        )

        return


    await process_file(

        update,

        local_file,

        job_id,

        job_dir
    )


async def handle_photo(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    user_id = (
        update.effective_user.id
    )


    if not user_allowed(
        user_id
    ):

        return


    photo = (
        update.message.photo[-1]
    )


    job_id, job_dir = (
        create_job_dir()
    )


    filename = "photo.jpg"


    local_file = os.path.join(

        job_dir,

        filename
    )


    job = {

        "id":
            job_id,

        "user_id":
            user_id,

        "dir":
            job_dir,

        "filename":
            filename,

        "file":
            local_file,

        "pdf":
            None,

        "page_count":
            0,

        "pages":
            None,

        "copies":
            1,

        "orientation":
            "portrait",

        "scale":
            100,

        "scale_mode":
            "percent",

        "queue_id":
            None
    }


    JOBS[job_id] = job


    try:

        tg_file = await photo.get_file()


        await tg_file.download_to_drive(

            local_file

        )


    except Exception as e:

        cleanup_job(
            job_id
        )


        await update.message.reply_text(

            f"❌ Ошибка загрузки:\n{e}"

        )

        return


    await process_file(

        update,

        local_file,

        job_id,

        job_dir
    )


async def update_preview(
    query,
    job
):

    # Тот же scale_pdf и те же параметры,
    # что использует worker перед печатью,
    # поэтому превью совпадает с бумажным результатом.
    scale_mode = job.get("scale_mode", "percent")

    preview_pdf = await asyncio.to_thread(
        scale_pdf,
        job["pdf"],
        job.get("scale", 100),
        os.path.join(
            job["dir"],
            f"preview_{scale_mode}_{job.get('scale', 100)}_{job['orientation']}.pdf"
        ),
        job["orientation"],
        scale_mode
    )

    preview = await asyncio.to_thread(

        render_first_page,

        preview_pdf,

        job["dir"],

        job["orientation"]
    )


    with open(
        preview,
        "rb"
    ) as photo:

        media = InputMediaPhoto(

            media=photo,

            caption=job_text(job),

            parse_mode="HTML"
        )


        await query.edit_message_media(

            media=media,

            reply_markup=build_keyboard(job)
        )


async def callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = (
        update.callback_query
    )


    await query.answer()


    data = query.data.split(":")


    action = data[0]


    if action == "noop":

        return


    job_id = data[1]


    job = JOBS.get(
        job_id
    )


    if not job:

        await query.answer(

            "Задание больше не существует.",

            show_alert=True
        )

        return


    if (

        job["user_id"]

        !=

        query.from_user.id

    ):

        await query.answer(

            "⛔ Это не ваше задание.",

            show_alert=True
        )

        return


    # ---------------------------------------------------------
    # ОРИЕНТАЦИЯ
    # ---------------------------------------------------------

    if action == "ori":

        orientation = data[2]


        if orientation not in (

            "portrait",

            "landscape"

        ):

            return


        job["orientation"] = (
            orientation
        )


        await update_preview(

            query,

            job
        )


        return


    # ---------------------------------------------------------
    # МАСШТАБ
    # ---------------------------------------------------------

    if action == "scale":

        value = data[2] if len(data) > 2 else ""

        # Режимы вписывания в лист A4.
        if value in ("fit", "fill"):
            job["scale_mode"] = value

            await update_preview(query, job)
            return

        try:
            scale = int(value)
        except ValueError:
            await query.answer("Недопустимый масштаб.", show_alert=True)
            return

        if scale not in (50, 75, 100, 125, 150, 200):
            await query.answer("Недопустимый масштаб.", show_alert=True)
            return

        # Любой процентный масштаб выключает режим A4.
        job["scale"] = scale
        job["scale_mode"] = "percent"

        await update_preview(query, job)
        return


    # ---------------------------------------------------------
    # КОПИИ
    # ---------------------------------------------------------

    if action == "copy":

        change = int(
            data[2]
        )


        job["copies"] += change


        if job["copies"] < 1:

            job["copies"] = 1


        if job["copies"] > 99:

            job["copies"] = 99


        await query.edit_message_caption(

            caption=job_text(job),

            parse_mode="HTML",

            reply_markup=build_keyboard(job)

        )


        return


    # ---------------------------------------------------------
    # СТРАНИЦЫ
    # ---------------------------------------------------------

    if action == "pages":

        mode = data[2]


        if mode == "all":

            job["pages"] = None


            await query.edit_message_caption(

                caption=job_text(job),

                parse_mode="HTML",

                reply_markup=build_keyboard(job)

            )


            return


        if mode in (

            "range",

            "list"

        ):

            context.user_data[
                "waiting_pages"
            ] = job_id


            if mode == "range":

                text = (

                    "🔢 <b>Введите диапазон страниц</b>\n\n"

                    "Например:\n"

                    "<code>3-7</code>"

                )

            else:

                text = (

                    "🔢 <b>Введите страницы</b>\n\n"

                    "Например:\n"

                    "<code>1,3,5,8</code>"

                )


            await query.message.reply_text(

                text,

                parse_mode="HTML"

            )


            return


    # ---------------------------------------------------------
    # ПЕЧАТЬ
    # ---------------------------------------------------------

    if action == "print":

        ready, error = await asyncio.to_thread(

            printer_ready

        )


        if not ready:

            await query.answer(

                "❌ " + error,

                show_alert=True

            )

            return


        try:

            queue_id = await asyncio.to_thread(

                add_job,

                job["user_id"],

                str(
                    query.from_user.username
                    or
                    ""
                ),

                query.message.chat_id,

                job["filename"],

                job["pdf"],

                job["pages"],

                job["copies"],

                job["orientation"],

                job.get("scale", 100),

                job.get("scale_mode", "percent")
            )


            job["queue_id"] = queue_id


            await query.edit_message_caption(

                caption=(

                    "✅ <b>Задание добавлено "
                    "в очередь печати</b>\n\n"

                    f"🆔 Задание: #{queue_id}\n"

                    f"📄 {job['filename']}\n"

                    f"📑 Страницы: "
                    f"{job['pages'] or 'Все'}\n"

                    f"📚 Копии: {job['copies']}\n"

                    f"🔍 Масштаб: "
                    f"{scale_label(job.get('scale', 100), job.get('scale_mode', 'percent'))}\n"

                    f"📐 Ориентация: "
                    f"{orientation_text(job['orientation'])}\n\n"

                    "⏳ Печать выполняется "
                    "последовательно.\n\n"

                    f"❌ Для отмены: "
                    f"<code>/cancel {queue_id}</code>"

                ),

                parse_mode="HTML"

            )


            # PDF нужен worker.
            #
            # Каталог JOBS здесь НЕ удаляем.


        except Exception as e:

            await query.edit_message_caption(

                caption=(

                    "❌ <b>Ошибка добавления "
                    "в очередь</b>\n\n"

                    f"<code>{str(e)}</code>"

                ),

                parse_mode="HTML"

            )


        return


    # ---------------------------------------------------------
    # ОТМЕНА ТЕКУЩЕГО ДОКУМЕНТА
    # ---------------------------------------------------------

    if action == "cancel":

        cleanup_job(
            job_id
        )


        await query.edit_message_caption(

            caption="❌ Печать отменена."

        )


async def handle_text(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    job_id = context.user_data.get(
        "waiting_pages"
    )


    if not job_id:

        return


    job = JOBS.get(
        job_id
    )


    if not job:

        context.user_data.pop(
            "waiting_pages",
            None
        )

        return


    if (

        job["user_id"]

        !=

        update.effective_user.id

    ):

        return


    text = update.message.text.strip()


    # ---------------------------------------------------------
    # ДИАПАЗОН
    # ---------------------------------------------------------

    if re.fullmatch(

        r"\d+\s*-\s*\d+",

        text

    ):

        start, end = map(

            int,

            re.split(

                r"\s*-\s*",

                text

            )

        )


        if start < 1 or end < start:

            await update.message.reply_text(

                "❌ Неверный диапазон."

            )

            return


        if end > job["page_count"]:

            await update.message.reply_text(

                f"❌ В документе только "
                f"{job['page_count']} страниц."

            )

            return


        job["pages"] = (

            f"{start}-{end}"

        )


    # ---------------------------------------------------------
    # ОТДЕЛЬНЫЕ СТРАНИЦЫ
    # ---------------------------------------------------------

    elif re.fullmatch(

        r"\d+(\s*,\s*\d+)*",

        text

    ):

        numbers = [

            int(x.strip())

            for x in text.split(",")

        ]


        if any(

            x < 1

            or

            x > job["page_count"]

            for x in numbers

        ):

            await update.message.reply_text(

                f"❌ Допустимы страницы "
                f"от 1 до "
                f"{job['page_count']}."

            )

            return


        numbers = list(

            dict.fromkeys(
                numbers
            )

        )


        job["pages"] = ",".join(

            map(
                str,
                numbers
            )

        )


    else:

        await update.message.reply_text(

            "❌ Неверный формат.\n\n"

            "Диапазон:\n"
            "<code>3-7</code>\n\n"

            "Отдельные страницы:\n"
            "<code>1,3,5,8</code>",

            parse_mode="HTML"

        )

        return


    context.user_data.pop(

        "waiting_pages",

        None

    )


    await update.message.reply_text(

        job_text(job),

        parse_mode="HTML",

        reply_markup=build_keyboard(job)

    )


def main():

    if not BOT_TOKEN:

        raise RuntimeError(

            "TELEGRAM_BOT_TOKEN "
            "не задан."

        )


    os.makedirs(

        TEMP_DIR,

        exist_ok=True

    )


    init_db()


    app = (

        Application

        .builder()

        .token(BOT_TOKEN)

        .build()

    )


    app.add_handler(

        CommandHandler(

            "start",

            start

        )

    )


    app.add_handler(

        CommandHandler(

            "status",

            status_command

        )

    )


    app.add_handler(

        CommandHandler(

            "queue",

            queue_command

        )

    )


    app.add_handler(

        CommandHandler(

            "history",

            history_command

        )

    )


    app.add_handler(

        CommandHandler(

            "cancel",

            cancel_command

        )

    )


    app.add_handler(

        MessageHandler(

            filters.Document.ALL,

            handle_document

        )

    )


    app.add_handler(

        MessageHandler(

            filters.PHOTO,

            handle_photo

        )

    )


    app.add_handler(

        CallbackQueryHandler(

            callback

        )

    )


    app.add_handler(

        MessageHandler(

            filters.TEXT
            &
            ~filters.COMMAND,

            handle_text

        )

    )


    print(

        "Telegram Print Bot started"

    )


    app.run_polling()


if __name__ == "__main__":

    main()

import os
import subprocess

from PIL import Image
from pypdf import PdfReader, PdfWriter, Transformation


OFFICE_EXTENSIONS = {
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
    ".csv"
}


IMAGE_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png"
}

# Лист A4 в пунктах (210 x 297 мм).
A4_WIDTH_PT = 595.276
A4_HEIGHT_PT = 841.89

# Техническое поле, чтобы принтер не срезал края.
FIT_MARGIN_MM = 5.0

SCALE_MODE_PERCENT = "percent"
SCALE_MODE_FIT = "fit"
SCALE_MODE_FILL = "fill"


def convert_office_to_pdf(
    filename,
    output_dir
):

    os.makedirs(
        output_dir,
        exist_ok=True
    )


    profile_dir = os.path.join(
        output_dir,
        ".libreoffice-profile"
    )


    os.makedirs(
        profile_dir,
        exist_ok=True
    )


    output_filename = (
        os.path.splitext(
            os.path.basename(filename)
        )[0]
        + ".pdf"
    )


    output_pdf = os.path.join(
        output_dir,
        output_filename
    )


    # Если PDF остался от предыдущей
    # попытки, удаляем его.

    if os.path.exists(
        output_pdf
    ):

        os.remove(
            output_pdf
        )


    cmd = [
        "libreoffice",

        "--headless",

        "--nologo",

        "--nodefault",

        "--nofirststartwizard",

        (
            "-env:UserInstallation="
            f"file://{profile_dir}"
        ),

        "--convert-to",
        "pdf",

        "--outdir",
        output_dir,

        filename
    ]


    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=180
    )


    # LibreOffice иногда пишет предупреждение
    # в stderr или возвращает ненулевой код,
    # хотя PDF уже успешно создан.
    #
    # Поэтому проверяем именно наличие
    # конечного PDF.

    if not os.path.exists(
        output_pdf
    ):

        error = (
            result.stderr.strip()
            or result.stdout.strip()
            or "LibreOffice не создал PDF."
        )

        raise RuntimeError(
            error
        )


    if os.path.getsize(
        output_pdf
    ) == 0:

        raise RuntimeError(
            "LibreOffice создал пустой PDF."
        )


    return output_pdf


def image_to_pdf(
    filename,
    output
):

    image = Image.open(
        filename
    )


    if image.mode not in (
        "RGB",
        "L"
    ):

        image = image.convert(
            "RGB"
        )


    image.save(
        output,
        "PDF",
        resolution=300
    )


    return output


def prepare_file(
    filename,
    orientation="portrait"
):

    ext = os.path.splitext(
        filename
    )[1].lower()


    # PDF

    if ext == ".pdf":

        return filename


    # Изображения

    if ext in IMAGE_EXTENSIONS:

        output = (
            os.path.splitext(
                filename
            )[0]
            + ".pdf"
        )


        return image_to_pdf(
            filename,
            output
        )


    # DOC / DOCX / XLS / XLSX
    # и остальные офисные форматы

    if ext in OFFICE_EXTENSIONS:

        return convert_office_to_pdf(
            filename,
            os.path.dirname(filename)
        )


    raise RuntimeError(
        f"Неподдерживаемый формат файла: {ext}"
    )


def normalize_scale(scale, scale_mode=None):
    """Корректно разбирает параметры масштабирования задания."""
    mode = str(scale_mode or SCALE_MODE_PERCENT).strip().lower()

    if mode not in (SCALE_MODE_FIT, SCALE_MODE_FILL):
        if mode != SCALE_MODE_PERCENT:
            raise ValueError("Неизвестный режим масштабирования.")

        mode = SCALE_MODE_PERCENT

    # Для режимов A4 точное значение процента не важно,
    # поэтому пустое значение считаем сто процентами.
    if scale is None or scale == "":
        scale = 100

    try:
        percent = int(scale)
    except (TypeError, ValueError):
        raise ValueError("Масштаб должен быть целым числом.")

    if not 10 <= percent <= 200:
        raise ValueError("Масштаб должен быть от 10 до 200%.")

    return mode, percent


def scale_label(scale, scale_mode=None):
    """Человекочитаемое значение масштаба для подписей бота."""
    mode = str(scale_mode or SCALE_MODE_PERCENT)

    if mode == SCALE_MODE_FIT:
        return "📄 Вписать A4"

    if mode == SCALE_MODE_FILL:
        return "🖼 Заполнить A4"

    try:
        return f"{int(scale)}%"
    except (TypeError, ValueError):
        return "—"


def scale_pdf(
    filename,
    scale,
    output=None,
    orientation="portrait",
    scale_mode=None
):
    """Готовит PDF к печати.

    Единая точка трансформации и для предпросмотра, и для печати:
    оба места вызывают её с одинаковыми параметрами, поэтому
    результат на бумаге совпадает с превью.

    scale_mode:
        percent - прежний режим: контент масштабируется на scale
                  процентов внутри страницы исходного размера;
        fit     - контент целиком вписывается в лист A4 с
                  техническими полями FIT_MARGIN_MM, центрируется,
                  ничего не обрезается;
        fill    - контент масштабируется так, чтобы полностью
                  закрыть лист A4, центрируется, выступающие за
                  пределы листа края обрезаются.
    """
    if orientation not in ("portrait", "landscape"):
        raise ValueError("Недопустимая ориентация страницы.")

    mode, scale_percent = normalize_scale(scale, scale_mode)

    base, ext = os.path.splitext(filename)

    if output is None:
        tag = scale_percent if mode == SCALE_MODE_PERCENT else mode
        output = f"{base}_print_{orientation}_{tag}{ext}"

    reader = PdfReader(filename)
    if reader.is_encrypted and not reader.decrypt(""):
        raise RuntimeError("Не удалось открыть защищённый паролем PDF.")

    # Габариты листа A4 с учётом выбранной ориентации.
    sheet_width, sheet_height = A4_WIDTH_PT, A4_HEIGHT_PT

    if orientation == "landscape":
        sheet_width, sheet_height = sheet_height, sheet_width

    margin_pt = FIT_MARGIN_MM * 72.0 / 25.4

    writer = PdfWriter()

    for source_page in reader.pages:
        # Normalize PDF /Rotate metadata before inspecting dimensions.
        if source_page.get("/Rotate", 0):
            source_page.transfer_rotation_to_content()

        width = float(source_page.mediabox.width)
        height = float(source_page.mediabox.height)

        if width <= 0 or height <= 0:
            raise ValueError("В исходном PDF задан пустой размер страницы.")

        is_landscape = width > height
        wants_landscape = orientation == "landscape"

        if is_landscape != wants_landscape:
            source_page.rotate(90)
            source_page.transfer_rotation_to_content()
            width = float(source_page.mediabox.width)
            height = float(source_page.mediabox.height)

        if mode == SCALE_MODE_PERCENT:
            factor = scale_percent / 100.0
            out_width, out_height = width, height

        elif mode == SCALE_MODE_FIT:
            out_width, out_height = sheet_width, sheet_height
            factor = min(
                (out_width - 2 * margin_pt) / width,
                (out_height - 2 * margin_pt) / height
            )

        else:
            out_width, out_height = sheet_width, sheet_height
            factor = max(out_width / width, out_height / height)

        if factor <= 0:
            raise ValueError("Не удалось рассчитать масштаб страницы.")

        target_page = writer.add_blank_page(
            width=out_width,
            height=out_height
        )

        # Границы листа фиксируются жёстко: в режиме fill всё,
        # что выступает за пределы A4, именно обрезается.
        target_page.mediabox.lower_left = (0, 0)
        target_page.mediabox.upper_right = (out_width, out_height)
        target_page.cropbox.lower_left = (0, 0)
        target_page.cropbox.upper_right = (out_width, out_height)

        offset_x = (out_width - width * factor) / 2.0
        offset_y = (out_height - height * factor) / 2.0

        transform = (
            Transformation()
            .scale(factor)
            .translate(tx=offset_x, ty=offset_y)
        )

        target_page.merge_transformed_page(
            source_page,
            transform,
            over=True
        )

    with open(output, "wb") as file_obj:
        writer.write(file_obj)

    if not os.path.exists(output) or os.path.getsize(output) == 0:
        raise RuntimeError("Не удалось создать PDF для печати.")

    return output

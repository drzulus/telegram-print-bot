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


def scale_pdf(
    filename,
    scale_percent,
    output=None,
    orientation="portrait"
):
    """Apply scale and requested page orientation directly to PDF content."""
    try:
        scale_percent = int(scale_percent)
    except (TypeError, ValueError):
        raise ValueError("Масштаб должен быть целым числом.")

    if not 10 <= scale_percent <= 200:
        raise ValueError("Масштаб должен быть от 10 до 200%.")
    if orientation not in ("portrait", "landscape"):
        raise ValueError("Недопустимая ориентация страницы.")

    base, ext = os.path.splitext(filename)
    if output is None:
        output = f"{base}_print_{orientation}_{scale_percent}{ext}"

    reader = PdfReader(filename)
    writer = PdfWriter()
    if reader.is_encrypted and not reader.decrypt(""):
        raise RuntimeError("Не удалось открыть защищённый паролем PDF.")

    factor = scale_percent / 100.0
    for source_page in reader.pages:
        # Normalize PDF /Rotate metadata before inspecting dimensions.
        if source_page.get("/Rotate", 0):
            source_page.transfer_rotation_to_content()

        width = float(source_page.mediabox.width)
        height = float(source_page.mediabox.height)
        is_landscape = width > height
        wants_landscape = orientation == "landscape"

        if is_landscape != wants_landscape:
            source_page.rotate(90)
            source_page.transfer_rotation_to_content()
            width = float(source_page.mediabox.width)
            height = float(source_page.mediabox.height)

        target_page = writer.add_blank_page(width=width, height=height)
        offset_x = (width - width * factor) / 2.0
        offset_y = (height - height * factor) / 2.0
        transform = Transformation().scale(factor).translate(tx=offset_x, ty=offset_y)
        target_page.merge_transformed_page(source_page, transform, over=True)

    with open(output, "wb") as file_obj:
        writer.write(file_obj)

    if not os.path.exists(output) or os.path.getsize(output) == 0:
        raise RuntimeError("Не удалось создать PDF для печати.")
    return output

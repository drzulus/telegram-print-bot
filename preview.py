import os
import subprocess

from PIL import Image


def render_first_page(
    pdf_file,
    output_dir,
    orientation="portrait"
):
    """Render the first PDF page and make its preview match print orientation."""
    if orientation not in ("portrait", "landscape"):
        raise ValueError("Неизвестная ориентация страницы.")

    os.makedirs(output_dir, exist_ok=True)

    output_prefix = os.path.join(
        output_dir,
        f"preview_{orientation}"
    )
    output_file = output_prefix + ".png"

    if os.path.exists(output_file):
        os.remove(output_file)

    cmd = [
        "pdftoppm",
        "-f", "1",
        "-singlefile",
        "-png",
        "-r", "120",
        pdf_file,
        output_prefix
    ]

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=60
    )

    if result.returncode != 0:
        raise RuntimeError(
            result.stderr.strip()
            or "pdftoppm завершился с ошибкой."
        )

    if not os.path.exists(output_file):
        raise RuntimeError(
            "Не удалось создать предпросмотр первой страницы."
        )

    # CUPS получает orientation-requested=portrait/landscape.
    # Повторяем это поведение в предпросмотре: поворачиваем страницу
    # только тогда, когда её текущие пропорции не соответствуют выбору.
    with Image.open(output_file) as image:
        width, height = image.size
        is_landscape = width > height
        needs_rotation = (
            (orientation == "landscape" and not is_landscape)
            or (orientation == "portrait" and is_landscape)
        )

        if needs_rotation:
            rotated = image.transpose(Image.Transpose.ROTATE_90)
            rotated.save(output_file, format="PNG")

    return output_file
